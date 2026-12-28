"""A second, more demanding test for each protocol program, written after breakit.py showed what the first ones let through.

The other end is the same third-party core. New are: rules about the wires themselves (when may a line move, how many clock edges, what is
the line at rest), noise, a host that is late, a clock that rests at either level, and a CAN bus with a rival and a broken frame."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../cores", "../errata", "../fuzz", "../partner")]

import test_cores as cores  # noqa: E402
from lib.board import R, run  # noqa: E402
import braavos.bitasm as bitasm  # noqa: E402
import programs  # noqa: E402
from firmware import SPI_TARGET  # noqa: E402
from protocols import can, jtag, swd  # noqa: E402
import test_can as can_fw  # noqa: E402
import test_jtag as jtag_fw  # noqa: E402
import test_ps2_partner  # noqa: E402
import test_swd as swd_fw  # noqa: E402
import test_usb_partner  # noqa: E402

basic = cores.basic


def assemble(text):
    return bitasm.assemble(text)            # looked up late: breakit.py puts its own in its place


def queued(b, engine):
    out = []
    while b.read(R.eng(engine, R.E_STATUS)) & 0x20:
        out.append(b.read(R.eng(engine, R.E_RXFIFO)))
        assert len(out) < 9, "more words than the queue can hold"
    return out


def watch(b, *bits):
    """The levels of some wires on every clock from now on."""
    seen = []
    b.every_clock.append(lambda s: seen.append(tuple(f(s) for f in bits)))
    return seen


def spi_frames(seen):
    """[(clock edges, bits read at the rising edge)] of each time that chip select is low, from (clk, data, cs) on every clock.
    Raises if the clock moves or rests high while chip select is high, or if the data moves while the clock is high."""
    out = []
    for (c0, d0, s0), (c1, d1, s1) in zip(seen, seen[1:]):
        if s1:
            assert not c1, "clock high without chip select"
        elif s0:
            assert not c1 and not c0, "chip select falls while the clock moves"
            out.append([])
        else:
            assert not (c0 and c1 and d0 != d1), "data moves while the clock is high"
            if c1 and not c0:
                out[-1].append(d1)
    return [sum(v << 7 - i for i, v in enumerate(f)) if len(f) == 8 else f for f in out]


def uart():
    """Glitches in the idle line, a line held low (break), and frames whose stop bit is directly followed by the next start."""
    bit = 64
    for program, ticks in ((basic.UART_RX, 2), (programs.UART_RX, 8)):
        b = cores.bench_chip()
        b.ui = 1
        b.setup_engine(1, assemble(program), div=bit // ticks, shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False),
                       lanein0=R.lane_in(R.ui(0)))
        b.write(R.glob(R.G_CTRL), 2)
        b.clock(300)

        def send(v, bit=bit):
            for x in [0] + [v >> i & 1 for i in range(8)] + [1]:
                b.ui = x
                b.clock(bit)
        for v in (0xA3, 0x00, 0xFF):
            send(v)
        b.clock(3 * bit)
        for width, rest in ((1, 100), (9, 40), (24, 9), (24, 200)):              # shorter than half a bit: nothing was sent
            b.ui = 0
            b.clock(width)
            b.ui = 1
            b.clock(rest)
        if ticks == 8:                                                             # it looks at four places; high at only one of them
            for at in range(4, 32, 2):
                for level, width in ((0, at), (1, 9), (0, 20), (1, 100)):
                    b.ui = level
                    b.clock(width)
        b.clock(12 * bit)
        assert queued(b, 1) == [0xA3, 0x00, 0xFF], "a glitch counts as a character"
        send(0x5C)
        b.clock(12 * bit)
        assert queued(b, 1) == [0x5C]
        b.ui = 0
        b.clock(35 * bit)                                                          # a break is one character of zeros, not three
        b.ui = 1
        b.clock(12 * bit)
        assert queued(b, 1) == [0], "a break is read more than once"
        send(0x96)
        b.clock(2 * bit)
        assert queued(b, 1) == [0x96]
        for off in (-2, 2):                                                        # 3 % fast and slow, at any moment
            for k in range(bit):
                b.clock(3 * bit + k)
                send(0x55 + k, bit + off)
                assert queued(b, 1) == [0x55 + k], (off, k)


def spi_controller():
    """Frames one at a time and four queued at once; the rules for clock and chip select."""
    b = cores.bench("bench_spi_slave", [f"spi-slave/{f}.v" for f in ("spi_module", "pos_edge_det", "neg_edge_det")])
    b.setup_engine(3, assemble(basic.SPI_CONTROLLER), div=4, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False, autopull=False),
                   lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}, 3: {"oe"}}), lanein1=R.lane_in(R.ui(0), 0))
    for pin, lane in ((3, 3), (1, 0), (2, 1)):
        b.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(3, lane))
    b.write(R.glob(R.G_CTRL), 8)
    b.clock(200)
    seen = watch(b, lambda s: s.wire_clk, lambda s: s.wire_mosi, lambda s: s.wire_cs)
    b.clock(20)
    assert seen[-1][0] == 0 and seen[-1][2] == 1, "not at rest"
    words = [0x9F, 0x00, 0xA5, 0xFF, 0x3C]
    b.sim.tx_data = 0x6B
    b.write(R.eng(3, R.E_TXFIFO), words[0])
    b.clock(700)
    b.write(R.eng(3, R.E_TXFIFO) , words[1])
    for w in words[2:]:
        b.write(R.eng(3, R.E_TXFIFO), w)
    b.clock(2500)
    assert spi_frames(seen) == words
    assert queued(b, 3)[0] == 0x6B


def spi_target():
    """MISO may only move while the clock is low, and the target has to follow a clock that is held for long at either level."""
    b = cores.bench_chip()
    b.ui = 0
    b.setup_engine(0, assemble(SPI_TARGET), div=1, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False),
                   lanecfg=R.lane_cfg({3: {"oe"}}), lanein0=R.lane_in(R.ui(0), R.ui(1)))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 3))
    for v in (0x11, 0xC2, 0x7E):
        b.write(R.eng(0, R.E_TXFIFO), v)
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(30)
    got, sent = [], [0x9F, 0x05, 0xA5]
    for k in range(24):
        data = sent[k // 8] >> 7 - k % 8 & 1
        b.ui = data << 1
        b.clock(15 if k % 5 else 300)
        before = b.sim.uo_out & 1
        got.append(before)
        b.ui = data << 1 | 1
        for _ in range(15 if k % 3 else 300):
            b.clock()
            assert b.sim.uo_out & 1 == before, "MISO moves while the clock is high"
        b.ui = data << 1
    b.clock(60)
    assert [sum(got[8 * i + j] << 7 - j for j in range(8)) for i in range(3)] == [0x11, 0xC2, 0x7E]
    assert queued(b, 0) == sent


def i2c_controller():
    """The lines' order and times (fast mode), a target that holds the clock at any place, a transfer whose bytes are there from the start and
    a program that is started before there is anything to send."""
    b = cores.bench_chip()
    low, wave, st = [-99, -99], [], dict(n=0, falls=0, hold=0, ack=False, holds={})

    def bus(s):
        st["n"] += 1
        pulled = [s.uio_oe >> p & 1 and not s.uio_out >> p & 1 for p in (0, 1)]
        pulled[0] |= st["ack"]
        if st["hold"]:
            st["hold"] -= 1
            pulled[1] = True
        for p in (0, 1):
            if pulled[p]:
                low[p] = st["n"]
        sda, scl = (int(st["n"] - low[p] >= 10) for p in (0, 1))
        if wave and wave[-1][1] and not scl:
            st["ack"] = st["falls"] > 0 and st["falls"] % 9 == 8
            st["hold"] = st["holds"].get(st["falls"], 0)
            st["falls"] += 1
        wave.append((sda, scl))
        s.uio_in = 0xFC | scl << 1 | sda
    b.every_clock.append(bus)
    b.setup_engine(1, assemble(programs.I2C_CONTROLLER), div=7,
                   shift=R.shift_cfg(tx_bits=9, rx_bits=9, tx_lsb=False, rx_lsb=False, autopull=False),
                   lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(R.uio(0), R.uio(1)))
    b.write(R.eng(1, R.E_PC), 0b0011)
    for p in (0, 1):
        b.write(R.glob(R.G_PINSEL) + R.uio(p), R.pinsel(1, p))
    for early, holds, data in ((True, {}, (0x54, 0xDE, 0x00)), (False, {5: 900, 9: 500, 18: 900}, (0x54, 0xFF))):
        st.update(falls=0, holds=holds, ack=False)
        wave.clear()
        if early:                                                                    # started first, then written
            b.write(R.eng(1, R.E_CTRL), 3)
            b.clock(1000)
            assert all(w == (1, 1) for w in wave), "moves without anything to send"
        for v in data:
            b.write(R.eng(1, R.E_TXFIFO), v << 1 | 1)
        if not early:
            b.write(R.eng(1, R.E_CTRL), 3)
        b.clock(12000)
        assert not b.read(R.eng(1, R.E_CTRL)) & 1, "never ends"
        assert queued(b, 1) == [v << 1 for v in data]
        events, since = [], 0
        for i in range(1, len(wave)):
            (d0, c0), (d1, c1) = wave[i - 1], wave[i]
            if (d0, c0) != (d1, c1):
                what = ("START" if d0 else "STOP") if c0 and c1 else "rise" if c1 > c0 else "fall" if c0 > c1 else "data"
                assert c0 == c1 or d0 == d1, "both lines move at once"
                if events:
                    events[-1][1] = (i - since) * 1e3 / 60
                events.append([what, None, d1])
                since = i
        names = [e[0] for e in events]
        assert names[0] == "START" and names[-1] == "STOP" and names.count("START") == names.count("STOP") == 1, names
        bits = [e[2] for e in events if e[0] == "rise"]
        assert len(bits) == 9 * len(data) + 1 and [sum(bits[9 * i + j] << 7 - j for j in range(8)) for i in range(len(data))] == list(data)
        last = {}
        t = 0
        for what, length, _ in events:                                               # I2C specification, fast mode
            if what == "fall":
                assert t - last.get("rise", last.get("START")) >= 600, "clock high too short, or START held too short"
            if what == "rise":
                assert t - last["fall"] >= 1300, "clock low too short"
                assert t - last.get("data", -1e9) >= 100, "data set up too late"
            if what == "STOP":
                assert t - last["rise"] >= 600, "STOP too early"
            last[what] = t
            t += length or 0


def clock_edges(seen):
    return sum(a[0] < c[0] for a, c in zip(seen, seen[1:]))


def probe(module, pins, inputs, clock_pin, words, tx_bits, rx_bits, div, lanes, data_wires, echo):
    """The host waits before it starts, and the probe's clock may only move for bits that were asked for. `data_wires` stay while it is high."""
    b = cores.bench_chip()
    b.ui = 0
    b.every_clock.append(lambda s: echo(b, s))
    b.setup_engine(0, assemble(module.PROBE), div=div, shift=R.shift_cfg(tx_bits=tx_bits, rx_bits=rx_bits), lanecfg=lanes, **inputs)
    b.write(R.eng(0, R.E_PC), 0b0110)
    for pin, lane in pins:
        b.write(R.glob(R.G_PINSEL) + pin, R.pinsel(0, lane))
    b.clock(50)
    seen = watch(b, clock_pin, *data_wires)
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(800)
    assert clock_edges(seen) == 0, "clock without data"
    back = []
    for k, w in enumerate(words):
        b.write(R.eng(0, R.E_TXFIFO), w)
        if k > 1:
            back += queued(b, 0)
    for _ in range(6):
        b.clock(16 * 4 * div)
        back += queued(b, 0)
    rises = [i for i in range(1, len(seen)) if seen[i][0] > seen[i - 1][0]]
    assert len(rises) == 16 // len(data_wires) * len(words), (len(rises), "clock edges")
    for a, c in zip(seen, seen[1:]):
        assert not (a[0] and c[0] and a[1:] != c[1:]), "data moves while the clock is high"
    out = [seen[i][1:] for i in rises]
    lengths = [len(piece) for piece in runs(seen, rises)]
    assert min(lengths) >= div, "clock too short"
    return b, back, out


def runs(seen, rises):
    """The pieces of the clock line at one level, between the first and the last rise."""
    piece, last = [], None
    for x in seen[rises[0]:rises[-1]]:
        if x[0] != last and piece:
            yield piece
            piece = []
        last = x[0]
        piece.append(x)


def rest(b, clock_pin):
    assert clock_pin(b.sim) == 0, "the clock rests high"
    assert not b.read(R.eng(0, R.E_CTRL)) & 1, "never ends"


def jtag_probe():
    words = [0x9C35, 0x03FF, 0xA5A5, 0x1234, 0x8001, 0x7E18]
    clock = lambda s: s.uo_out >> 1 & 1  # noqa: E731

    def echo(b, s):                                                                     # the target answers with TDI, inverted
        b.ui = (1 - (s.uo_out >> 3 & 1)) << 3
    b, back, out = probe(jtag_fw, [(R.uo(i + 1), i) for i in range(3)], dict(lanein1=R.lane_in(0, R.ui(3))), clock, words, 16, 8, 90,
                         R.lane_cfg({0: {"oe"}, 1: {"oe"}, 2: {"oe"}}), (lambda s: s.uo_out >> 2 & 1, lambda s: s.uo_out >> 3 & 1), echo)
    assert [x for pair in out for x in pair] == [w >> i & 1 for w in words for i in range(16)]
    tdi = [w >> i & 1 for w in words for i in range(1, 16, 2)]
    assert back == [sum((1 - v) << i for i, v in enumerate(tdi[k:k + 8])) for k in range(0, len(tdi), 8)]
    rest(b, clock)


def swd_probe():
    words = [0x9C35, 0x03FF, 0xA5A5, 0x1234]
    clock = lambda s: s.uo_out & 1  # noqa: E731

    def echo(b, s):
        s.uio_in = 0xFE | int(not (s.uio_oe & 1 and not s.uio_out & 1))
    b, back, out = probe(swd_fw, [(R.uo(0), 0), (R.uio(0), 1)], dict(lanein0=R.lane_in(0, R.uio(0))), clock, words, 16, 16, 30,
                         R.lane_cfg({0: {"oe"}, 1: {"od"}}), (lambda s: int(not (s.uio_oe & 1 and not s.uio_out & 1)),), echo)
    assert [x for (x,) in out] == [w >> i & 1 for w in words for i in range(16)]
    assert back == words and not b.read(R.eng(0, R.E_CTRL)) & 1


def can_node():
    """The core asks for something else, asks with a second frame right behind, asks while a third node takes the bus from the answer, asks
    three times more, and asks with one bit broken on the way."""
    b = cores.bench("bench_can", ["can/RTL/can_top.v", "can/RTL/can_level_packet.v", "can/RTL/can_level_bit.v"])
    asked, other = can.Frame(0x456, b"\x12\x34\x56\x78"), can.Frame(0x456, b"\x12\x34\x56\x79")
    answer = can.Frame(0x7E8, b"\x04\x41\x0C\x1A\xF8\xAA\xAA\xAA")

    class Bus:
        def __init__(self, *_):
            pass
    with cores.borrowed(can_fw, b, CanBus=Bus, OBD_REQUEST=asked, OBD_ANSWER=answer) as dut:
        run(can_fw.start_node(dut, 500_000))
    b.clock(1440)
    b.record(can=lambda s: s.wire_can)

    def send(*frames):
        for f in frames:
            b.sim.tx_data, b.sim.tx_valid = int.from_bytes(f.data, "big"), 1
            b.until(lambda s: s.tx_ready, 40000)
            b.clock()
            b.sim.tx_valid = 0

    def seen(wait):
        b.clock(wait)
        frames = can.decode(b.waves["can"][1:], 500_000)
        out = [(r.frame, r.acked, list(r.errors)) for r in frames]
        gaps = [(d.start_ns - a.start_ns) / 2000 - len(a.frame.wire()) for a, d in zip(frames, frames[1:]) if a.frame]
        assert min(gaps, default=9) > 2.9, gaps
        b.waves["can"][:] = [(b.ns, 1)]
        return out
    ok = lambda f: (f, True, [])  # noqa: E731
    send(other)
    assert seen(50000) == [ok(other)], "answers the wrong request"
    send(asked, other)
    assert seen(90000) == [ok(asked), ok(answer), ok(other)], "two requests in a row"
    # A third node begins together with the answer and wins the bus; the answer has to follow
    urgent, chip = can.Frame(0x001, b"\x55"), []
    send(asked)
    b.until(lambda s: not s.wire_can, 5000)
    b.until(lambda s: not s.chip_txd, 20000)                                         # the acknowledge
    b.clock(300)
    b.until(lambda s: not s.chip_txd, 20000, "answer")
    for v in urgent.wire():
        b.sim.disturb = 1 - v
        b.clock(90)
        chip.append(b.sim.chip_txd)
        b.clock(30)
    b.sim.disturb = 0
    assert chip[-9] == 0, "the loser does not acknowledge the winner"
    assert seen(60000) == [ok(asked), ok(urgent), ok(answer)], "with a rival"
    for _ in range(3):
        send(asked)
        assert seen(60000) == [ok(asked), ok(answer)]
    # One recessive bit in the data is pulled low: the core notices and sends an error frame, then the same again
    send(asked)
    b.until(lambda s: not s.wire_can, 5000)
    wire = asked.wire()
    at = next(i for i in range(30, 60) if wire[i] and wire[i - 1] and not wire[i + 1])
    b.clock(at * 120 + 4)
    b.sim.disturb = 1
    b.clock(112)
    b.sim.disturb = 0
    b.clock(100_000)
    b.waves["can"][:] = [(b.ns, 1)]
    send(asked)
    assert seen(60000) == [ok(asked), ok(answer)], "after a broken frame"
    end = b.read(R.SRAM_BASE + 7)
    log = can_fw.parse_log(b.read(R.SRAM_BASE + can_fw.LOG, end - can_fw.LOG))
    assert log == [other, asked, other, asked, urgent, asked, asked, asked, asked, asked], log      # the frame that won is there too


def usb_mouse():
    for situation in test_usb_partner.SITUATIONS:
        test_usb_partner.test_mouse(situation, "good")


def ps2_keyboard():
    for situation in test_ps2_partner.SITUATIONS:
        test_ps2_partner.test_keyboard(situation)


TESTS = dict(uart=uart, spi_controller=spi_controller, spi_target=spi_target, i2c_controller=i2c_controller, jtag=jtag_probe,
             swd=swd_probe, can=can_node, usb=usb_mouse, ps2=ps2_keyboard)

if __name__ == "__main__":
    import time
    import traceback
    for n, f in TESTS.items():
        t = time.time()
        try:
            f()
            print(n, "ok", round(time.time() - t, 1), "s")
        except Exception:
            print(n, "FAILED")
            traceback.print_exc(limit=-2)
