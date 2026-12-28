# SPDX-License-Identifier: Apache-2.0
"""Checks of the line models themselves (plain pytest, no simulator): python -m pytest test_models.py

The models judge the chip, so they are compared with sources outside this project: published
packets and CRC check values, Python's zlib, and sigrok's USB and CAN decoders."""

import random
import zlib

import pytest

from protocols import can, eth10, jtag, line, ps2, sigrok, swd, usb_ls
from protocols.line import crc_bits, msb_first

needs_sigrok = pytest.mark.skipif(not sigrok.available(), reason="sigrok-cli is not installed")
MSG = b"123456789"


def test_published_crcs():
    """Check values from the CRC catalogue (reveng.sourceforge.io)."""
    assert crc_bits([b for c in MSG for b in msb_first(c, 8)], 15, can.CRC_POLY, 0) == 0x059E   # CRC-15/CAN
    assert usb_ls.crc16(MSG) == 0xB4C8                                                         # CRC-16/USB
    assert eth10.fcs(MSG) == (0xCBF43926).to_bytes(4, "little")                                # CRC-32


def test_published_usb_packets():
    """The packets every USB host sends first (GET_DESCRIPTOR to address 0)."""
    assert usb_ls.token("SETUP", 0, 0) == bytes.fromhex("2d0010")
    assert usb_ls.data("DATA0", bytes.fromhex("8006000100004000")) == bytes.fromhex("c38006000100004000dd94")
    assert usb_ls.data("DATA1", b"") == bytes.fromhex("4b0000")
    assert usb_ls.handshake("ACK") == b"\xd2"


def test_fcs_against_zlib():
    rng = random.Random(1)
    for n in (1, 60, 500):
        d = rng.randbytes(n)
        assert eth10.fcs(d) == zlib.crc32(d).to_bytes(4, "little")


def usb_corpus():
    rng = random.Random(2)
    out = [usb_ls.token("SETUP", 0, 0), usb_ls.token("IN", 0x7F, 0xF), usb_ls.token("OUT", 0x15, 0xE),
           usb_ls.handshake("ACK"), usb_ls.handshake("NAK"), usb_ls.handshake("STALL"),
           usb_ls.data("DATA1", b""), usb_ls.data("DATA0", b"\xff" * 8), usb_ls.data("DATA1", b"\0" * 8)]
    return out + [usb_ls.data(rng.choice(["DATA0", "DATA1"]), rng.randbytes(rng.randrange(9))) for _ in range(30)]


@pytest.mark.parametrize("ppm", [0, 14000, -14000])
def test_usb_round_trip(ppm):
    for i, p in enumerate(usb_corpus()):
        (r,) = usb_ls.decode(usb_ls.waveform(p, ppm=ppm, jitter_ns=20, seed=i, start_ns=500),
                             rate_tolerance=usb_ls.RATE_TOLERANCE)
        assert (r.raw, r.errors) == (p, [])


def test_usb_model_rejects_damage():
    good = usb_ls.data("DATA0", b"\x12\x34\xff\xff")
    for bit in range(8, 8 * len(good)):
        bad = bytearray(good)
        bad[bit // 8] ^= 1 << (bit % 8)
        assert usb_ls.check_bytes(bytes(bad)), f"bit {bit}"
    levels = usb_ls.levels(good)
    assert usb_ls.decode(usb_ls.edges(levels[:-2] + [usb_ls.J], usb_ls.BIT_NS))[0].errors     # one-bit EOP
    seven = [usb_ls.K, usb_ls.J] * 3 + [usb_ls.K] * 9 + [usb_ls.SE0] * 2 + [usb_ls.J]
    assert any("seven" in e for e in usb_ls.decode(usb_ls.edges(seven, usb_ls.BIT_NS))[0].errors)


@needs_sigrok
def test_usb_against_sigrok():
    for p in usb_corpus():
        got = " | ".join(sigrok.usb_packets(usb_ls.waveform(p, start_ns=0)))
        name = usb_ls.NAMES[p[0] & 0xF]
        assert name in got and "ERR" not in got.upper(), got
        if name in usb_ls.DATAS:
            assert all(f"{b:02X}" in got for b in p[1:-2]), got
    bad = bytearray(usb_ls.data("DATA0", b"\x01\x02"))
    bad[1] ^= 1
    assert "ERR" in " ".join(sigrok.usb_packets(usb_ls.waveform(bytes(bad)))).upper()


CRC_TAIL_STUFFED = can.Frame(0x16, b"\x5a")


def can_corpus():
    rng = random.Random(3)
    out = [can.Frame(0), can.Frame(0x7FF, b"\xff" * 8), can.Frame(0x555, b"\0" * 8), can.Frame(0x123, rtr=True, dlc=4),
           can.Frame(0, b"\0" * 8, ext=True), can.Frame(0x1FFFFFFF, b"\xff" * 8, ext=True), CRC_TAIL_STUFFED]
    for _ in range(60):
        ext = rng.random() < 0.5
        out.append(can.Frame(rng.getrandbits(29 if ext else 11), rng.randbytes(rng.randrange(9)), ext))
    return out


@pytest.mark.parametrize("ppm", [0, 4000, -4000])
def test_can_round_trip(ppm):
    for i, f in enumerate(can_corpus()):
        (r,) = can.decode(can.waveform(f, 500_000, ack=i % 2, ppm=ppm, jitter_ns=50, seed=i, start_ns=100), 500_000)
        assert (r.frame, r.acked, r.errors) == (f, bool(i % 2), [])


def test_corpus_has_a_stuff_bit_after_the_crc():
    """The corner that is easy to forget: the CRC's last five bits can need a stuffed bit."""
    u = CRC_TAIL_STUFFED.unstuffed()
    assert len(can.stuff(u)) == len(can.stuff(u[:-1])) + 2
    assert CRC_TAIL_STUFFED in can_corpus()


def test_can_model_rejects_damage():
    f = can.Frame(0x2A5, b"\x11\x22\x33")
    wire = f.wire(ack=True)
    for i in range(1, len(wire) - can.EOF_BITS - 2):
        bad = wire[:i] + [1 - wire[i]] + wire[i + 1:] + [1] * 12
        rx = can.parse_bits(bad)
        assert rx.errors or rx.frame != f, f"wire bit {i}"


@needs_sigrok
def test_can_against_sigrok():
    for f in can_corpus():
        if f.rtr:
            continue                 # sigrok wrongly expects data bytes in a remote frame
        got = sigrok.can_fields(can.waveform(f, 500_000, ack=True), 500_000)
        text = " | ".join(got)
        assert "error" not in text.lower(), text
        assert f"{can.crc_bits(f.header_and_data(), 15, can.CRC_POLY, 0):#x}" in text.lower().replace("0x0", "0x"), text
        data = [int(a.rsplit("0x", 1)[1], 16) for a in got if a.startswith("Data byte")]
        assert bytes(data) == f.data, text
        assert (f"{f.id:#x}" in text.lower()) or f.id == 0, (f, text)


def eth_corpus():
    rng = random.Random(4)
    mac = lambda: rng.randbytes(6)
    return [eth10.frame(mac(), mac(), 0x0800, rng.randbytes(n)) for n in (0, 46, 47, 100, 301)] + \
           [eth10.frame(b"\xff" * 6, mac(), 0x0806, b"\xff" * 60), eth10.frame(mac(), mac(), 0x88B5, b"\0" * 46)]


@pytest.mark.parametrize("ppm", [0, 100, -100])
def test_eth_round_trip(ppm):
    for i, f in enumerate(eth_corpus()):
        (r,) = eth10.decode(eth10.waveform(f, ppm=ppm, jitter_ns=5, seed=i, start_ns=333))
        assert (r.raw, r.errors) == (f, [])


def test_eth_model_rejects_damage():
    f = bytearray(eth_corpus()[1])
    f[20] ^= 4
    assert "bad FCS" in eth10.decode(eth10.waveform(bytes(f)))[0].errors


# ---------------------------------------------------------------------------------------------
# PS/2, JTAG, SWD
# ---------------------------------------------------------------------------------------------

def test_ps2_round_trip():
    assert ps2.frame(0x1C) == [0, 0, 0, 1, 1, 1, 0, 0, 0, 0, 1]          # the A key: three 1s, parity 0
    for b in range(256):
        (r,) = ps2.decode(ps2.waveform(b, start_ns=1000))
        assert (r.byte, r.from_host, r.errors) == (b, False, [])
    assert ps2.unpack([0] + [1] * 8 + [0, 1])[2] == ["parity error"]
    assert ps2.decode(ps2.waveform(0x5A, period_ns=50_000))[0].errors, "accepted a 20 kHz clock"


@needs_sigrok
def test_ps2_against_sigrok():
    for b in (0x00, 0x1C, 0xAA, 0xF0, 0xFF):
        text = " ".join(sigrok.ps2_items(ps2.waveform(b)))
        assert f"Data: {b:02x}" in text and "Parity OK" in text, text


def jtag_session():
    """Reset, read the ID, write and read back the user register with a pause, bypass."""
    s = jtag.reset() + jtag.scan("DR", jtag.bits(0, 32)) + jtag.scan("IR", jtag.bits(0xA, 4))
    s += jtag.scan("DR", jtag.bits(0xBEEF, 16)) + jtag.scan("DR", jtag.bits(0x1234, 16), pause_after=5)
    return s + jtag.scan("IR", jtag.bits(0xF, 4)) + jtag.scan("DR", jtag.bits(0b1011001, 7))


JTAG_ID = 0x4BA00477                                                     # Arm's JTAG debug port


def run_tap(steps):
    tap = jtag.Tap(JTAG_ID, user=0x5AA5)
    return [(tms, tdi, tap.step(tms, tdi)) for tms, tdi in steps]


def test_jtag_session():
    assert len(jtag.NEXT) == 16
    for s in jtag.STATES:                                                # five 1s reset from anywhere
        for _ in range(5):
            s = jtag.NEXT[s][1]
        assert s == "RESET"
    got = [(s.kind, jtag.value(s.tdo)) for s in jtag.decode(run_tap(jtag_session()))]
    assert got == [("DR", JTAG_ID), ("IR", 1), ("DR", 0x5AA5), ("DR", 0xBEEF), ("IR", 1), ("DR", 0b0110010)]


@needs_sigrok
def test_jtag_against_sigrok():
    steps = run_tap(jtag.reset() + jtag.scan("DR", jtag.bits(0, 32)) + jtag.scan("IR", jtag.bits(0xA, 4))
                    + jtag.scan("DR", jtag.bits(0xBEEF, 16)) + jtag.reset())
    want = []
    for s in jtag.decode(steps):
        want += [(s.kind, "TDI", jtag.value(s.tdi), len(s.tdi)), (s.kind, "TDO", jtag.value(s.tdo), len(s.tdo))]
    assert len(want) == 6 and sigrok.jtag_scans(jtag.waveform(steps, 1000)) == want


def swd_session():
    return swd.connect() + swd.read(0, swd.DP_DPIDR) + swd.write(0, swd.DP_CTRL, 0x50000000) + \
        swd.read(0, swd.DP_CTRL) + swd.write(0, swd.DP_SELECT, 0xF0) + swd.read(1, 0xC) + swd.read(0, swd.DP_RDBUFF)


def test_swd_requests():
    """Request bytes as every debug probe's source lists them."""
    assert [swd.request(0, 1, 0x0), swd.request(0, 1, 0x4), swd.request(0, 1, 0xC)] == [0xA5, 0x8D, 0xBD]
    assert [swd.request(0, 0, 0x0), swd.request(0, 0, 0x4), swd.request(0, 0, 0x8)] == [0x81, 0xA9, 0xB1]


def test_swd_session():
    got = swd.decode(swd.run(swd.Target(), swd_session()))
    assert got[:2] == ["RESET", "RESET"]
    assert all(t.ack == swd.OK and not t.errors for t in got[2:])
    assert [t.data for t in got[2:]] == [0x2BA01477, 0x50000000, 0xF0000000, 0xF0, 0, 0x24770011]
    target = swd.Target()
    target.wait_next = 1
    waited = swd.connect() + swd.bits(0xA5, 8) + [None] * 5 + [0, 0] + swd.read(0, 0)
    got = swd.decode(swd.run(target, waited))
    assert [t.ack for t in got[2:]] == [swd.WAIT, swd.OK]
    silent = swd.decode(swd.run(swd.Target(), swd.read(0, 0)))           # no line reset first
    assert silent[0].ack == 7


@needs_sigrok
def test_swd_against_sigrok():
    session = swd_session()
    line = swd.run(swd.Target(), session)
    # sigrok takes the turnaround after a read for a possible start bit. Nobody drives the line there,
    # so its level means nothing: show sigrok a 0.
    for i in range(1, len(line)):
        if session[i] is not None and session[i - 1] is None and session[i] == 0:
            line[i - 1] = 0
    text = " | ".join(sigrok.swd_items(swd.waveform(line, 1000)))
    for item in ("LINERESET", "JTAG->SWD", "IDCODE", "0x2ba01477", "W CTRL/STAT", "0x50000000", "R CTRL/STAT",
                 "0xf0000000", "W SELECT", "0x000000f0", "R APc", "RDBUFF", "0x24770011"):
        assert item in text, (item, text)
    assert text.count("OK") == 6


# ---------------------------------------------------------------------------------------------
# Every complaint has been heard once: a check that never failed may be one that cannot
# ---------------------------------------------------------------------------------------------
def says(errors, *words):
    """Exactly these complaints, in this order"""
    assert len(errors) == len(words) and all(w in e for w, e in zip(words, errors)), errors


def ps2_wave(bits, periods=(80_000,) * 11, lows=(40_000,) * 11):
    """(clk, data) edges with every clock as long, and as long low, as one likes. DATA changes while CLK is high."""
    t, out = 0.0, []
    for b, period, low in zip(bits, periods, lows):
        out += [(t, (1, b)), (t + (period - low) / 2, (0, b)), (t + (period + low) / 2, (1, b))]
        t += period
    return out + [(t, (1, 1))]


def one(n, value, rest, count=11):
    return [value if k == n else rest for k in range(count)]


def test_ps2_complaints():
    good = ps2.frame(0x1C)
    both = ps2.decode(ps2.waveform(0x1C) + [(t + 2e6, v) for t, v in ps2.waveform(0xF0)])          # two frames
    assert [(r.byte, r.start_ns, r.errors) for r in both] == [(0x1C, 20_000, []), (0xF0, 2_020_000, [])]
    says(ps2.unpack([1] + good[1:])[2], "bad start bit")
    (r,) = ps2.decode(ps2_wave(good[:7]))
    assert (r.byte, r.from_host, r.start_ns) == (None, False, 20_000)
    says(r.errors, "only 7 clocks")
    (r,) = ps2.decode(ps2_wave(good[:10]))
    says(r.errors, "only 10 clocks")
    host = ps2.decode([(-300_000, (1, 1)), (-200_000, (0, 1)), (-90_000, (0, 0)), (-80_000, (1, 0))] + ps2_wave(good[:10] + [0]))
    assert [(r.byte, r.from_host, r.errors) for r in host] == [(0x1C, True, [])]                    # its CLK low is no clock
    for period, low in ((60_000, 30_000), (100_000, 50_000)):                                       # the limits themselves are allowed
        assert ps2.decode(ps2_wave(good, (period,) * 11, (low,) * 11))[0].errors == []
    for n in range(1, 9):
        # the time from the fall of clock n to the next one is half of each
        says(ps2.decode(ps2_wave(good, one(n, 118_000, 80_000), one(n, 40_000, 40_000)))[0].errors, f"clock {n - 1} is low", f"clock {n} is low")
    for n in range(11):
        says(ps2.decode(ps2_wave(good, lows=one(n, 28_000, 40_000)))[0].errors[-1:], f"clock {n} is low for 28000")
        says(ps2.decode(ps2_wave(good, lows=one(n, 52_000, 40_000)))[0].errors[-1:], f"clock {n} is low for 52000")
    assert ps2.decode(ps2_wave(good)[:-2])[0].errors == []                                          # the recording ends in the last clock
    slow = ps2.decode(ps2_wave(good, (102_000,) * 11, (50_000,) * 11))[0].errors
    assert len(slow) == 20 and "102000 ns long" in slow[0] and "low for 50000 of 102000" in slow[1]
    fast = ps2.decode(ps2_wave(good, (59_000,) * 11, (29_500,) * 11))[0].errors
    assert len(fast) == 21 and "59000 ns long" in fast[0]


def test_can_complaints():
    f = can.Frame(0x2A5, b"\x11\x22\x33")
    body, tail = can.stuff(f.unstuffed()), [1, 0, 1] + [1] * can.EOF_BITS
    assert can.parse_bits(body + tail).errors == []
    for at, word in ((0, "dominant CRC delimiter"), (2, "dominant ACK delimiter")):
        says(can.parse_bits(body + tail[:at] + [0] + tail[at + 1:]).errors, word)
    for k in range(can.EOF_BITS):
        bad = can.parse_bits(body + tail[:3 + k] + [0] + tail[4 + k:])
        says(bad.errors, "dominant bit in end of frame")
    wrong = f.unstuffed()
    wrong[-1] ^= 1
    says(can.parse_bits(can.stuff(wrong) + tail).errors, "CRC error")
    for n, state in ((10, "body"), (len(body), "crc_delim"), (len(body) + 1, "ack"), (len(body) + 2, "ack_delim"), (len(body) + 3, "eof"),
                     (len(body) + 9, "eof")):
        says(can.parse_bits((body + tail)[:n]).errors, f"frame stops in {state}")
    assert can.parse_bits((body + tail)[:len(body) - 1]).frame is None
    zeros = can.Frame(0, b"\0").wire()
    assert zeros[:6] == [0, 0, 0, 0, 0, 1]
    says(can.parse_bits(zeros[:5] + [0] + zeros[6:]).errors, "stuff error at wire bit 6")
    long = can.parse_bits(can.Frame(5, rtr=True, dlc=8).wire(ack=True))                             # a remote frame has no data
    assert (long.frame, long.acked, long.errors, long.wire_bits) == (can.Frame(5, rtr=True, dlc=8), True, [], len(can.Frame(5, rtr=True, dlc=8).wire()))
    nine = can.Frame(5, b"12345678", dlc=9)                                                         # nine to fifteen mean eight
    assert can.parse_bits(nine.wire()).frame == can.Frame(5, b"12345678")


@pytest.mark.parametrize("bitrate", [500_000, 125_000])
def test_can_waveform_details(bitrate):
    """When a frame began, how far the edges are off, two frames in one recording, and how much clock error is too much."""
    bit = 1e9 / bitrate
    a, b = can.Frame(0x123, b"\x55"), can.Frame(0x1ABCDEFF, b"\x00\xff", ext=True)
    first = can.waveform(a, bitrate, ack=True, start_ns=7000)
    second = can.waveform(b, bitrate, start_ns=7000 + 200 * bit)
    x, y = can.decode(first + second, bitrate)
    assert (x.frame, x.start_ns, x.acked, y.frame, y.start_ns, y.acked) == (a, 7000, True, b, 7000 + 200 * bit, False)
    assert max(x.jitter_ns, y.jitter_ns) < 1e-3 and x.errors == y.errors == []
    off = can.decode(can.waveform(a, bitrate, jitter_ns=bit / 20, seed=1), bitrate)[0]
    assert bit / 40 < off.jitter_ns <= bit / 10 and off.errors == []
    shifted = [(t + (bit * 0.15 if k == 3 else 0), v) for k, (t, v) in enumerate(can.waveform(a, bitrate))]
    assert can.decode(shifted, bitrate)[0].jitter_ns == pytest.approx(bit * 0.15, rel=0.01)
    assert not can.decode(can.waveform(b, bitrate, ppm=60_000), bitrate)[0].frame == b


def eth_wave(levels, last=600.0):
    """Levels of half a bit time, and how long the last high one lasts"""
    w = eth10.edges(levels, eth10.HALF_NS)
    return w + [(w[-1][0] + last, 0)] if w[-1][1] else w


def test_eth_complaints():
    good = eth_corpus()[1]
    half = eth10.halves(good)
    ends = half[:-7]                                                                                # without the idle pulse
    assert eth10.decode(eth_wave([0] + half))[0].errors == []
    assert len(good) == 64 and eth10.check(good) == [] and eth10.check(eth10.frame(b"1" * 6, b"2" * 6, 0x800, b"x" * 1500)) == []
    short = good[:59] + eth10.fcs(good[:59])
    says(eth10.check(short), "63 byte frame")
    long = b"y" * 1515
    says(eth10.check(long + eth10.fcs(long)), "1519 byte frame")
    says(eth10.check(good[:-1] + bytes([good[-1] ^ 1])), "bad FCS")
    one_ended = ends if ends[-1] else ends + [1]
    for width, words in ((245, []), (232, ["idle pulse is 232 ns"]), (130, ["idle pulse is 130 ns"])):
        w = eth10.edges([0] + one_ended, eth10.HALF_NS)
        middle = w[-1][0]                                                                           # the last rise, in the middle of a last 1
        got = eth10.decode(w + [(middle + eth10.HALF_NS + width, 0)])
        says(got[0].errors, *words)
        assert got[0].idl_ns == pytest.approx(width)
    b = eth10.lsb_first(eth10.PREAMBLE + good)
    bits = lambda v: [x for y in v for x in (1 - y, y)]  # noqa: E731
    idle = [1] * 6 + [0]
    says(eth10.decode(eth_wave([0] + bits(b[:-1]) + idle))[0].errors, "511 bits is not a whole", "63 byte frame", "bad FCS")
    says(eth10.decode(eth_wave([0] + bits([1, 0] * 40) + idle))[0].errors, "no SFD")
    n = next(k for k in range(200, 300) if b[k + 1] != b[k - 1])                                    # so that there is an edge at both ends of bit n
    lost = bits(b)
    lost[2 * n:2 * n + 2] = [1 - b[n - 1]] * 2
    says(eth10.decode(eth_wave([0] + lost + idle))[0].errors[:1], f"no transition in the middle of bit {n}")
    low = eth10.decode(eth10.edges([0] + bits(b + [0]) + [0] * 9 + [1], eth10.HALF_NS))[0]
    assert "frame does not end in a high idle pulse" in low.errors


def test_eth_waveform_details():
    f, g = eth_corpus()[1], eth_corpus()[3]
    w = eth10.waveform(f, start_ns=1000)
    v = eth10.waveform(g, start_ns=200_000)
    x, y = eth10.decode(w + v)
    assert (x.raw, y.raw, x.errors, y.errors) == (f, g, [], [])
    assert x.start_ns == 1000 + eth10.HALF_NS * 2 and x.jitter_ns < 1e-6 and x.idl_ns == pytest.approx(300)
    k = 40
    moved = [(t + (9 if n == k else 0), lv) for n, (t, lv) in enumerate(w)]
    assert eth10.decode(moved)[0].jitter_ns == pytest.approx(9)


def usb_wave(levels, widths=None):
    """(dp, dm) edges; `widths`: {number of a level's change: ns that it comes late}"""
    w = usb_ls.edges(levels, usb_ls.BIT_NS)
    return [(t + (widths or {}).get(k, 0), v) for k, (t, v) in enumerate(w)]


def nrzi(bits):
    line, out = usb_ls.J, []
    for b in bits:
        if not b:
            line = usb_ls.K if line == usb_ls.J else usb_ls.J
        out.append(line)
    return out


def test_usb_complaints():
    J, K, SE0 = usb_ls.J, usb_ls.K, usb_ls.SE0
    p = usb_ls.data("DATA0", b"\x12\x34")
    end = [SE0, SE0, J]
    lv = [J] * 3 + usb_ls.levels(p)
    ok = usb_ls.decode(usb_wave(lv))[0]
    assert (ok.raw, ok.errors, ok.start_ns, ok.end_ns, ok.eop_ns) == (p, [], pytest.approx(2000), pytest.approx((len(lv) - 1) * usb_ls.BIT_NS),
                                                                      pytest.approx(2 * usb_ls.BIT_NS))
    count = len(usb_wave(lv))
    # one edge late: this interval too long, the next too short
    for late, words in ((94, []), (97, ["ns between edges is +97", "ns between edges is -97"])):
        got = usb_ls.decode(usb_wave(lv, {5: late}))[0]
        says(got.errors, *words)
        assert got.jitter_ns == pytest.approx(late)
    step = {k: 70 if k == 5 else 140 for k in range(5, count)}                                      # two intervals too long in a row
    says(usb_ls.decode(usb_wave(lv, step))[0].errors, )
    step = {k: 80 if k == 5 else 160 for k in range(5, count)}
    says(usb_ls.decode(usb_wave(lv, step))[0].errors, "paired jitter +160")
    says(usb_ls.decode(usb_wave(lv, step), rate_tolerance=usb_ls.RATE_TOLERANCE)[0].errors)
    for late, words in ((165, []), (175, ["paired jitter +175"])):                                  # a slow clock is allowed for in both intervals
        step = {k: late / 2 if k == 5 else late for k in range(5, count)}
        says(usb_ls.decode(usb_wave(lv, step), rate_tolerance=usb_ls.RATE_TOLERANCE)[0].errors, *words)
    for ns, words in ((1250.1, []), (1240, ["EOP is 1240 ns"]), (1499.9, []), (1510, ["EOP is 1510 ns"])):
        says(usb_ls.decode(usb_wave(lv, {count - 1: ns - 2 * usb_ls.BIT_NS}))[0].errors, *words)
    says(usb_ls.decode(usb_wave(lv[:-3] + [usb_ls.SE1, J]))[0].errors, "no EOP")
    says(usb_ls.decode(usb_wave(lv[:-3] + [SE0, SE0, K]))[0].errors[:1], "no EOP")
    assert usb_ls.decode(usb_wave(lv + [J] * 5 + usb_ls.levels(b"\xd2")))[1].raw == b"\xd2"          # goes on after a packet
    broken = lv[:-3] + [usb_ls.SE1, J, J] + usb_ls.levels(b"\xd2")                                  # and after one that breaks off
    assert [x.raw for x in usb_ls.decode(usb_wave(broken))] == [b"", b"\xd2"]
    sync = [0] * 7 + [1]
    says(usb_ls.decode(usb_wave([J] * 2 + nrzi([0] * 6 + [1] + usb_ls.lsb_first(b"\xd2")) + end))[0].errors[:1], "bad SYNC")
    says(usb_ls.decode(usb_wave([J] * 2 + nrzi(sync + usb_ls.lsb_first(b"\xd2") + [0, 1]) + end))[0].errors, "10 bits is not a whole")
    says(usb_ls.destuff([1] * 7 + [0])[1], "seven 1s in a row at bit 6")
    assert usb_ls.destuff([1] * 6 + [0] + [1] * 6 + [0, 1]) == ([1] * 13, [])


def test_usb_bytes():
    """What the packet check says of every kind of wrong packet"""
    for addr, endp in ((1 << k, 0) for k in range(7)):
        assert usb_ls.Packet(usb_ls.token("OUT", addr, 0xF), 0, 0, 0, 0).addr == addr and usb_ls.Packet(usb_ls.token("OUT", 0x7F, endp), 0, 0, 0, 0).endp == endp
    assert [usb_ls.Packet(usb_ls.token("OUT", 0x2A, e), 0, 0, 0, 0).endp for e in range(16)] == list(range(16))
    assert usb_ls.data("DATA0", [1, 2]) == usb_ls.data("DATA0", b"\x01\x02")
    tok, dat = usb_ls.token("IN", 3, 1), usb_ls.data("DATA1", b"\x01")
    for raw, word in ((b"", "empty packet"), (b"\xd3", "bad PID 0xd3"), (b"\xf0", "unknown PID 0xf0"), (b"\xd2\x00", "ACK with 2 bytes"), (tok[:2], "IN with 2 bytes"),
                      (tok + b"\0", "IN with 4 bytes"), (tok[:2] + bytes([tok[2] ^ 0x80]), "bad CRC5"), (dat[:2], "DATA1 with 2 bytes"),
                      (dat[:-1] + bytes([dat[-1] ^ 1]), "bad CRC16")):
        says(usb_ls.check_bytes(raw), word)
    p = usb_ls.Packet(usb_ls.token("SETUP", 0x55, 0xA), 0, 0, 0, 0)
    assert (p.name, p.addr, p.endp, usb_ls.Packet(dat, 0, 0, 0, 0).payload, usb_ls.Packet(b"", 0, 0, 0, 0).name) == ("SETUP", 0x55, 0xA, b"\x01", "?")


def test_swd_complaints():
    ok = swd.connect() + swd.write(0, swd.DP_SELECT, 0xF0)
    line = swd.run(swd.Target(), ok)
    start = len(swd.connect())
    assert swd.decode(line)[-1].errors == []
    bad = line[:]
    bad[start + 13 + 32] ^= 1                                                                       # the probe's parity
    says(swd.decode(bad)[-1].errors, "parity error")
    bad = line[:]
    bad[start + 5] ^= 1                                                                             # the parity of the request
    t = [x for x in swd.decode(bad) if x != "RESET"][0]
    assert (t.ap, t.read, t.addr, t.ack, t.data, t.errors) == (False, False, 8, None, None, ["bad request"])
    # the target: data with wrong parity is not taken, a wrong request shuts it until the next line reset
    d = swd.write(0, swd.DP_SELECT, 0xF0)
    d[8 + 5 + 32] ^= 1
    target = swd.Target()
    swd.run(target, swd.connect() + d)
    assert target.select == 0
    r = swd.read(0, 0)
    r[5] ^= 1
    target = swd.Target()
    got = swd.decode(swd.run(target, swd.connect() + r + [0] * 8 + swd.read(0, 0) + swd.line_reset() + swd.read(0, 0)))
    assert target.locked is False and [t.ack for t in got if t != "RESET"][-1] == swd.OK
    assert swd.decode([0] * 5 + [1] * 49 + [0] * 3)[:1] != ["RESET"] and swd.decode([0] * 5 + [1] * 50 + [0] * 3) == ["RESET"]
    target = swd.Target()
    assert [x for x in swd.run(target, [1] * 49 + [0] + swd.read(0, 0))][50 + 9:50 + 12] == [1, 1, 1]          # 49 ones do not reset


def test_jtag_states():
    """Every path is written down once: the steps of a scan with a rest, and what the chip answers on TDO at each of them"""
    states, s = [], "RESET"
    for tms, _ in jtag.reset() + jtag.scan("IR", [1, 0, 1, 1], pause_after=2) + jtag.scan("DR", [1, 0]):
        s = jtag.NEXT[s][tms]
        states.append(s)
    assert states == ["RESET"] * 5 + ["IDLE", "SELECT-DR", "SELECT-IR", "CAPTURE-IR", "SHIFT-IR", "SHIFT-IR", "EXIT1-IR", "PAUSE-IR", "PAUSE-IR", "EXIT2-IR",
                                      "SHIFT-IR", "SHIFT-IR", "EXIT1-IR", "UPDATE-IR", "IDLE", "SELECT-DR", "CAPTURE-DR", "SHIFT-DR", "SHIFT-DR", "EXIT1-DR",
                                      "UPDATE-DR", "IDLE"]
    assert jtag.reset() == [(1, 1)] * 5 + [(0, 1)]
    assert jtag.scan("IR", [1, 0, 1], pause_after=1) == [(1, 1), (1, 1), (0, 1), (0, 1), (1, 1), (0, 1), (0, 1), (1, 1), (0, 1), (0, 0), (1, 1), (1, 1), (0, 1)]
    assert jtag.scan("DR", [0, 1], pause_after=2) == jtag.scan("DR", [0, 1]) == [(1, 1), (0, 1), (0, 1), (0, 0), (1, 1), (1, 1), (0, 1)]

    tap = jtag.Tap(JTAG_ID, user=0x5AA5)
    assert [tap.step(0, 1) for _ in range(3)] == [1, 1, 1]                                          # TDO rests at 1
    got = lambda *scans: [(s.kind, jtag.value(s.tdo)) for s in jtag.decode(  # noqa: E731
        [(*x, tap.step(*x)) for part in scans for x in part], tap.state)]
    assert got(jtag.scan("IR", jtag.bits(0xA, 4)), jtag.scan("DR", jtag.bits(0xBEEF, 16)), jtag.scan("DR", jtag.bits(1, 16))) == \
        [("IR", 1), ("DR", 0x5AA5), ("DR", 0xBEEF)]
    assert tap.step(0, 1) == 1 and tap.user == 1
    assert got(jtag.reset(), jtag.scan("DR", jtag.bits(0, 32))) == [("DR", JTAG_ID)] and tap.user == 1   # a reset selects the ID code again
    assert jtag.Tap(JTAG_ID).user == 0
    with pytest.raises(AssertionError):
        jtag.Tap(JTAG_ID & ~1)
    w = jtag.waveform([(0, 1, 0), (1, 0, 1)], 100, start_ns=7)
    assert w == [(7, (0, 0, 1, 0)), (57, (1, 0, 1, 0)), (107, (0, 1, 0, 1)), (157, (1, 1, 0, 1)), (207, (0, 1, 1, 1))]


def test_line_helpers():
    assert line.from_lsb_first([1, 0, 0, 0, 0, 0, 0, 1] + [1] * 7) == b"\x81" and line.from_lsb_first([1] * 16) == b"\xff\xff"
    assert line.edges([1, 1, 0, 0, 1], 100, start_ns=5) == [(5, 1), (205, 0), (405, 1)]
    fast = line.edges([0, 1] * 50, 100, ppm=10_000)
    assert fast[-1][0] == pytest.approx(99 * 100 / 1.01) and line.edges([0, 1] * 50, 100, ppm=-10_000)[-1][0] == pytest.approx(99 * 100 / 0.99)
    rough = [t - 100 * i for i, (t, _) in enumerate(line.edges([0, 1] * 2000, 100, jitter_ns=10, seed=3))]
    assert rough[0] == 0 and -10 <= min(rough) < -9.9 and 9.9 < max(rough) <= 10 and abs(sum(rough) / 4000) < 0.5
    assert line.clean([(0, 1), (3, 1), (5, 0), (6, 0), (9, 1)]) == [(0, 1), (5, 0), (9, 1)]


def test_numbers_from_the_standards():
    """The senders and the judges share these numbers, so a wrong one would be wrong on both sides. Written down a second time here."""
    assert (can.EOF_BITS, can.IFS_BITS, can.CRC_POLY) == (7, 3, 0x4599)                             # ISO 11898-1: end of frame, intermission, CRC-15
    f = can.Frame(1, b"")
    assert f.wire()[-10:] == [1] * 10 and f.wire(ack=True)[-9:] == [0] + [1] * 8
    w = can.waveform(f, 1_000_000)
    assert w[-1] == (pytest.approx((len(can.stuff(f.unstuffed())) + (0 if can.stuff(f.unstuffed())[-1] == 0 else -1)) * 1000, abs=1001), 1)
    assert (eth10.BIT_NS, eth10.HALF_NS, eth10.IFG_NS) == (100, 50, 9600)                           # IEEE 802.3: 10 Mbit/s, 96 bits between frames
    assert (eth10.MIN_FRAME, eth10.MAX_FRAME, eth10.TP_IDL_NS, eth10.TX_JITTER_NS) == (64, 1518, 250, 11)
    assert eth10.PREAMBLE == b"\x55" * 7 + b"\xd5"
    assert eth10.halves(b"")[-7:] == [1] * 6 + [0]
    assert (ps2.CLK_NS, ps2.PHASE_NS) == ((60_000, 100_000), (30_000, 50_000))                      # IBM PS/2 manual: 10 to 16.7 kHz, 30 to 50 us each half
    assert (swd.OK, swd.WAIT, swd.FAULT, swd.RESET_ONES, swd.JTAG_TO_SWD) == (1, 2, 4, 50, 0xE79E)  # ADIv5: three bits, LSB first; at least 50 clocks
    assert (swd.DP_DPIDR, swd.DP_ABORT, swd.DP_CTRL, swd.DP_SELECT, swd.DP_RDBUFF) == (0, 0, 4, 8, 12)
    assert swd.connect() == [1] * 56 + [0, 1, 1, 1, 1, 0, 0, 1, 1, 1, 1, 0, 0, 1, 1, 1] + [1] * 56 + [0] * 4
    assert usb_ls.BIT_NS == pytest.approx(666.6667) and usb_ls.EOP_SE0_NS == (1250, 1500)           # USB 2.0, table 7-10, low speed
    assert (usb_ls.JITTER_NEXT_NS, usb_ls.JITTER_PAIR_NS, usb_ls.RATE_TOLERANCE, usb_ls.TURNAROUND_BITS) == (95, 150, 0.015, (2.0, 6.5))


def test_eth_preamble():
    """A chip that sends a preamble of the wrong length must not pass"""
    good, idle = eth_corpus()[1], [1] * 6 + [0]
    for octets in (6, 7, 8):
        bits = eth10.lsb_first(b"\x55" * octets + b"\xd5" + good)
        (r,) = eth10.decode(eth_wave([0] + [x for b in bits for x in (1 - b, b)] + idle))
        says(r.errors, *([] if octets == 7 else [f"preamble and SFD are {8 * octets + 8} bits"]))
        assert r.raw == good


def test_can_resync():
    """Clocks 1.5 % apart are read through resynchronising, and one late edge moves the sampling by a fifth of a bit at most"""
    f = can.Frame(0x0F0F0F0, b"\x0f" * 8, ext=True)
    bit = 1e9 / 500_000
    for ppm in (-15_000, 15_000):
        (r,) = can.decode(can.waveform(f, 500_000, ppm=ppm), 500_000)
        assert (r.frame, r.errors) == (f, [])
        assert can.decode(can.waveform(f, 500_000, ppm=ppm), 500_000, sjw=0)[0].frame != f          # and only through that
        assert bit * 0.05 < r.jitter_ns < bit * 0.2
    w = can.waveform(f, 500_000)
    k = next(k for k in range(5, len(w)) if w[k][1] == 0 and w[k + 1][0] - w[k][0] > 1.5 * bit)
    for late in (0.3, -0.24):                                                                       # one falling edge out of place, the next ones right
        (r,) = can.decode([(t + (late * bit if n == k else 0), v) for n, (t, v) in enumerate(w)], 500_000)
        assert (r.frame, r.errors, r.jitter_ns) == (f, [], pytest.approx(abs(late) * bit))
    (r,) = can.decode([(t + (0.4 * bit if n >= k else 0), v) for n, (t, v) in enumerate(w)], 500_000)
    assert (r.frame, r.errors, r.jitter_ns) == (f, [], pytest.approx(0.4 * bit))                    # the rest of the frame late: caught up in two steps


def test_can_corners():
    # an extended remote frame, bit by bit; the reserved bits are sent as 0 and accepted as 1
    f = can.Frame(0x15555AAA, ext=True, rtr=True, dlc=3)
    ident = [int(c) for c in f"{0x15555AAA:029b}"]
    head = [0] + ident[:11] + [1, 1] + ident[11:] + [1, 0, 0, 0, 0, 1, 1]
    assert f.unstuffed()[:-15] == head and can.parse_bits(f.wire()).frame == f
    tail = [1, 0, 1] + [1] * can.EOF_BITS
    for frame, at in ((f, (33, 34)), (can.Frame(0x155, b"\x42"), (14,))):
        b = frame.unstuffed()[:-15]
        for n in at:
            b[n] = 1
        got = can.parse_bits(can.stuff(b + can.msb_first(can.crc_bits(b, 15, can.CRC_POLY, 0), 15)) + tail)
        assert (got.frame, got.errors) == (frame, [])
    body = can.stuff(f.unstuffed())
    says(can.parse_bits(body + tail[:3] + [0, 0, 0] + [1] * 6).errors, "dominant bit in end of frame")             # one complaint is enough
    says(can.parse_bits(body + tail[:3] + [0] + [1] * 3).errors, "dominant bit in end of frame")

    # rising edges do not move the sampling; a recording may begin in the idle time and repeat a level
    g, bit = can.Frame(0x2B4, b"\x5c\x33"), 2000.0
    w = can.waveform(g, 500_000, start_ns=bit)
    k = next(k for k in range(3, len(w)) if w[k][1] == 1)
    for up, down in ((0.2, -0.1), (-0.2, 0.1)):
        moved = [(t + {k: up, k + 1: down}.get(n, 0) * bit, v) for n, (t, v) in enumerate(w)]
        (r,) = can.decode([(0, 1), (10, 1)] + moved + [(moved[-1][0] + 5, 1)], 500_000)
        assert (r.frame, r.errors, r.start_ns, r.jitter_ns) == (g, [], bit, pytest.approx(0.2 * bit))
    # an edge so early that it comes before the sampling point spoils the bit before it, and counts as early, not as late
    k = next(k for k in range(3, len(w)) if w[k][1] == 0 and w[k][0] - w[k - 1][0] > 1.5 * bit)
    (r,) = can.decode([(t - (0.3 * bit if n == k else 0), v) for n, (t, v) in enumerate(w)], 500_000)[:1]
    assert r.frame != g and 0.29 * bit <= r.jitter_ns <= 0.5 * bit


def test_eth_idle_after_either_bit():
    ends = set()
    for n in range(12):
        f = eth10.frame(b"1" * 6, b"2" * 6, 0x800, bytes([n]) * 50)
        w = eth10.waveform(f)
        (r,) = eth10.decode([(-900, 0), (-800, 0)] + w + [(w[-1][0] + 1, 0)])
        assert (r.raw, r.errors, r.idl_ns) == (f, [], pytest.approx(300))
        ends.add(f[-1] >> 7)
    assert ends == {0, 1}
    # a half bit may be 25 ns off before it is taken for something else
    w = eth10.waveform(f)
    for n, off, sound in ((100, 24, True), (100, -24, True), (100, 26, False)):
        (r, *_) = eth10.decode([(t + (off if k == n else 0), v) for k, (t, v) in enumerate(w)])
        assert (r.errors == []) == sound
        assert not sound or r.jitter_ns == pytest.approx(24)


def test_swd_target_registers():
    """What the target keeps, what it answers, and transfers that follow each other without a pause"""
    t = swd.Target()
    acks = lambda *parts: [(x.ack, x.data) for x in swd.decode(swd.run(t, [b for p in parts for b in p])) if x != "RESET"]  # noqa: E731
    rd, wr = lambda ap, a: swd.read(ap, a, idle=0), lambda ap, a, d: swd.write(ap, a, d, idle=0)  # noqa: E731
    idr, dp = 0x24770011, 0x2BA01477
    assert acks(swd.connect(), rd(0, swd.DP_DPIDR), wr(0, swd.DP_CTRL, 0xFFFFFFFF), rd(0, swd.DP_CTRL), wr(0, swd.DP_CTRL, 0), rd(0, swd.DP_CTRL)) == \
        [(1, dp), (1, 0xFFFFFFFF), (1, 0xF0000F00), (1, 0), (1, 0)]
    # the AP's ID register is at 0xFC: bank F, address C; an AP read is answered one transfer later
    assert acks(wr(0, swd.DP_SELECT, 0xF0), rd(1, 0xC), rd(0, swd.DP_RDBUFF)) == [(1, 0xF0), (1, 0), (1, idr)]
    assert acks(rd(1, 0x8), rd(1, 0xC), rd(1, 0x0), rd(0, swd.DP_RDBUFF)) == [(1, idr), (1, 0), (1, idr), (1, 0)]
    assert acks(wr(1, swd.DP_SELECT, 0), rd(1, 0xC), rd(0, swd.DP_RDBUFF))[-1] == (1, idr)          # an AP write leaves SELECT alone
    assert acks(wr(1, swd.DP_CTRL, 0x50000000), rd(0, swd.DP_CTRL))[-1] == (1, 0)
    assert acks(wr(0, swd.DP_SELECT, 0), rd(1, 0xC), rd(0, swd.DP_RDBUFF))[-1] == (1, 0)
    assert acks(rd(0, swd.DP_SELECT)) == [(1, 0)] and t.select == 0
    t.wait_next = 2
    ask = swd.bits(swd.request(False, True, 0), 8) + [None] * 5
    assert acks(ask, ask, rd(0, 0), rd(0, 0)) == [(2, None), (2, None), (1, dp), (1, dp)]
    # 50 ones are a line reset, 49 are not; it is needed after power-up and after a wrong request
    bad = swd.bits(swd.request(False, True, 0) ^ 0x20, 8)
    for ones, ack in ((49, 7), (50, 1)):
        for start in ([], [1] * 50 + [0, 0] + bad + [0] * 3):
            t = swd.Target()
            line = swd.run(t, start + [1] * ones + [0, 0] + rd(0, 0))
            assert swd.value(line[-37:-34]) == ack, (ones, start)
    w = swd.waveform([1, 0], 100, start_ns=3)
    assert w == [(3, (0, 1)), (53, (1, 1)), (103, (0, 0)), (153, (1, 0)), (203, (0, 1))]


def test_ps2_inhibit_and_waveform():
    w = ps2.waveform(0xAA, period_ns=80_000, start_ns=5)
    assert w[:3] == [(5, (1, 0)), (20_005, (0, 0)), (60_005, (1, 0))] and w[-1] == (880_005, (1, 1)) and len(w) == 34
    assert ps2.INHIBIT_NS == 100_000                                                                # the host holds CLK low for at least 100 us
