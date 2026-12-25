# SPDX-License-Identifier: Apache-2.0
"""Checks of the line models themselves (plain pytest, no simulator): python -m pytest test_models.py

The models judge the chip, so they are compared with sources outside this project: published
packets and CRC check values, Python's zlib, and sigrok's USB and CAN decoders."""

import random
import zlib

import pytest

from protocols import can, eth10, jtag, ps2, sigrok, swd, usb_ls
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
