"""Faults that makers of protocol hardware have published about their own chips, tried on this one.

Every test names the sheet and the number of the fault. What was read there is the condition and the symptom; the tests are ours.
Where a program of this project had the same fault, the old program is the control: the test has to fail on it."""

import os
import random
import sys
import tomllib

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz"), os.path.join(HERE, "..", "cores")]

import test_cores as cores  # noqa: E402
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

import firmware  # noqa: E402
import programs  # noqa: E402
import test as basic  # noqa: E402
import test_can as can_fw  # noqa: E402
from protocols import can  # noqa: E402

UART_SHIFT = R.shift_cfg(rx_bits=8, autopush=True, autopull=False)


def received(b, engine):
    out = []
    while b.read(R.eng(engine, R.E_STATUS)) & 0x20:
        out.append(b.read(R.eng(engine, R.E_RXFIFO)))
    return out


def frame(v):
    return [0] + [v >> i & 1 for i in range(8)] + [1]


# ---- UART -------------------------------------------------------------------------------------------

def uart_glitch(program, ticks, slow, widths=(2, 12, 32), bit=128):
    """A short 0 at every place in a stop bit, with the next start bit right behind it. `slow`: how much longer the sender's bits are.
    The glitch ends at least an eighth of a bit before the start bit. Returns (tries, wrong)."""
    b, rng, length = cores.bench_chip(), random.Random(5), bit * (1 + slow)
    b.ui = 1
    b.setup_engine(1, assemble(program), div=bit // ticks, shift=UART_SHIFT, lanein0=R.lane_in(R.ui(0)))
    b.write(R.glob(R.G_CTRL), 2)
    b.clock(50)
    tries = wrong = 0
    for at in range(0, bit, 4):
        for width in widths:
            if at + width > bit * 7 // 8 - 3:
                continue
            words = [rng.randrange(256) for _ in range(3)]
            wire = [x for v in words for x in frame(v)]
            levels = [wire[int(t / length)] for t in range(int(30 * length))]
            stop = int(9 * length) + 1
            levels[stop + at:stop + at + width] = [0] * width
            for v in levels + [1] * (3 * bit):
                b.ui = v
                b.clock()
            tries += 1
            wrong += received(b, 1) != words
    return tries, wrong


@pytest.mark.parametrize("slow", [-.02, 0, .02])
def test_glitch_in_the_stop_bit(slow):
    """STM32L433, 2.17.3: a glitch in the second half of the stop bit corrupts the next character."""
    tries, wrong = uart_glitch(programs.UART_RX, 8, slow)
    assert tries > 60 and wrong == 0
    if slow > 0:
        assert uart_glitch(basic.UART_RX, 2, slow)[1] > 0                         # control: the usual program has this fault


@pytest.mark.parametrize("program, ticks, ratios", [(basic.UART_RX, 2, (4, 4.27, 5, 6.25, 8.7)), (programs.UART_RX, 8, (8, 8.7, 9.33, 12.4))])
def test_few_clocks_to_a_bit(program, ticks, ratios):
    """STM32L433, 2.18.2: with a broken number of clocks to a bit, between 3 and 4, the receiver loses its place. Here from 4 (15 Mbaud) up."""
    for ratio in ratios:
        b, rng, per_tick = cores.bench_chip(), random.Random(int(ratio * 100)), ratio / ticks
        b.ui = 1
        b.setup_engine(1, assemble(program), div=int(per_tick), shift=UART_SHIFT, lanein0=R.lane_in(R.ui(0)))
        b.write(R.eng(1, R.E_DIV_FRAC), int(per_tick % 1 * 256))
        b.write(R.glob(R.G_CTRL), 2)
        b.clock(50)
        for _ in range(60):
            words = [rng.randrange(256) for _ in range(3)]
            wire = [x for v in words for x in frame(v)]
            begin, length = rng.random(), ratio * (1 + rng.uniform(-.01, .01))
            for t in range(int(45 * ratio)):
                k = int((t + begin) / length)
                b.ui = wire[k] if k < len(wire) else 1
                b.clock()
            assert received(b, 1) == words, ratio


def test_word_at_any_moment():
    """STM32L433, 2.16.9: a transfer stalls if its data is written at a certain moment. i.MX RT1050, ERR005829: a request made on a certain
    clock is never sent. Here: the next word is written on every clock of a frame and past its end."""
    for div, second, moments in ((25, False, range(550)), (50, True, range(100, 300))):       # the second word late, or only the third
        words_at_every_moment(div, second, moments)


def words_at_every_moment(div, second, moments):
    b, rng = cores.bench_chip(), random.Random(1)
    b.write(R.eng(0, R.E_PC), 15)
    b.setup_engine(0, assemble(basic.UART_TX), div=div, shift=R.shift_cfg(autopull=False), lanecfg=R.lane_cfg({0: {"oe"}}))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    b.write(R.glob(R.G_CTRL), 1)
    levels = []
    b.every_clock.append(lambda s: levels.append(s.uo_out & 1))
    for k in moments:
        levels.clear()
        words = [rng.randrange(256) for _ in range(3)]
        b.write(R.eng(0, R.E_CTRL), 3)                                             # the same tick phase every time
        b.write(R.eng(0, R.E_TXFIFO), words[0])
        b.clock(0 if second else k)
        b.write(R.eng(0, R.E_TXFIFO), words[1])
        b.clock(k if second else 0)
        b.write(R.eng(0, R.E_TXFIFO), words[2])
        b.clock(45 * div + 100)
        got, i = [], 1
        while i < len(levels):
            if levels[i - 1] and not levels[i]:
                got.append(sum(levels[i + (2 * n + 3) * div] << n for n in range(8)) if levels[i + 19 * div] else None)
                i += 19 * div
            i += 1
        assert got == words, (div, k)


# ---- I2C --------------------------------------------------------------------------------------------

def i2c(program, rise, hold_after=None, hold=0):
    """One byte to a target that acknowledges and, after falling clock edge `hold_after`, holds SCL for `hold` clocks. Lines take `rise`
    clocks to rise. Returns (number of STARTs, number of STOPs, shortest time from SCL high to STOP in ns)."""
    b = cores.bench_chip()
    low, wave, state = [0, 0], [], dict(n=0, falls=0, hold=0, ack=False)

    def bus(s):
        state["n"] += 1
        pulled = [s.uio_oe >> p & 1 and not s.uio_out >> p & 1 for p in (0, 1)]
        pulled[0] |= state["ack"]
        if state["hold"]:
            state["hold"] -= 1
            pulled[1] = True
        for p in (0, 1):
            if pulled[p]:
                low[p] = state["n"]
        sda, scl = (int(state["n"] - low[p] >= rise) for p in (0, 1))
        if wave and wave[-1][1] and not scl:
            state["ack"] = state["falls"] > 0 and state["falls"] % 9 == 8
            if state["falls"] == hold_after:
                state["hold"] = hold
            state["falls"] += 1
        wave.append((sda, scl))
        s.uio_in = 0xFC | scl << 1 | sda
    b.every_clock.append(bus)
    b.setup_engine(1, assemble(program), div=7, shift=R.shift_cfg(tx_bits=9, rx_bits=9, tx_lsb=False, rx_lsb=False, autopull=False),
                   lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(R.uio(0), R.uio(1)))
    b.write(R.eng(1, R.E_PC), 0b0011)
    for p in (0, 1):
        b.write(R.glob(R.G_PINSEL) + R.uio(p), R.pinsel(1, p))
    for w in (0x2A << 2 | 1, 0xDE << 1 | 1):
        b.write(R.eng(1, R.E_TXFIFO), w)
    state["falls"] = 0
    wave.clear()
    b.write(R.eng(1, R.E_CTRL), 3)
    b.clock(8000 + 2 * hold)
    assert received(b, 1) == [0x2A << 2, 0xDE << 1]
    starts = stops = rose = 0
    setup = []
    for i in range(1, len(wave)):
        (d0, c0), (d1, c1) = wave[i - 1], wave[i]
        if c1 and not c0:
            rose = i
        if c0 and c1:
            starts += d0 > d1
            stops += d1 > d0
            if d1 > d0:
                setup.append((i - rose) * 1000 / 60)
    return starts, stops, min(setup, default=None)


def test_slow_clock_line():
    """STM32F405, 2.10.4: the set-up time of a repeated START is too short when SCL rises slowly or the target stretches the clock.
    Our controller did the same to the STOP; with a target that is busy after the last byte there was no STOP at all."""
    for case in ((1,), (18,), (60,), (5, 9, 600), (5, 18, 600), (5, 18, 6000)):
        starts, stops, setup = i2c(programs.I2C_CONTROLLER, *case)
        assert (starts, stops) == (1, 1) and setup >= 600, case                    # fast mode asks for 600 ns
    assert i2c(firmware.I2C_CONTROLLER, 5, 18, 600)[1] == 0                         # control: the old program


# ---- SPI --------------------------------------------------------------------------------------------

def spi_setup(b, pins, idle_first):
    if idle_first:
        b.write(R.eng(3, R.E_PC), 0b1110)                                          # CS high, SCK low, before the pins are handed over
    b.setup_engine(3, assemble(basic.SPI_CONTROLLER), div=25, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False, autopull=False),
                   lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}, 3: {"oe"}}), lanein1=R.lane_in(R.ui(0), 0))
    for pin, lane in pins:
        b.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(3, lane))
    b.write(R.glob(R.G_CTRL), 0b1000)
    b.clock(100)


def test_no_clock_edge_during_setup():
    """STM32F405, 2.12.2: becoming a controller sends a clock edge that nobody asked for. Here the pins are 0 after reset, so chip select
    is active, and lanes are 1: handing over the clock pin first, as the first tests do, gives the target one clock edge."""
    def edges(pins, idle_first):
        b, seen = cores.bench_chip(), []
        b.every_clock.append(lambda s: seen.append((s.uo_out >> 1 & 1, s.uo_out >> 3 & 1)))
        spi_setup(b, pins, idle_first)
        return sum(a[0] != c[0] and not c[1] for a, c in zip(seen, seen[1:]))
    usual = ((1, 0), (2, 1), (3, 3))
    assert edges(usual, idle_first=True) == 0
    assert edges(usual[::-1], idle_first=False) == 0                               # or chip select first
    assert edges(usual, idle_first=False) == 1                                     # control


def test_stop_at_any_moment():
    """nRF52840, 214: a target stopped in mid-transfer begins the next one with an unsent byte. i.MX RT1050, ERR006032: aborting on a certain
    clock sends a wrong frame. STM32L433, 2.20.2: stopping cuts the last clock short.
    Here: after a stop the pins stay as they are and nothing of the broken byte comes back. But words still in the queue are sent first:
    there is no command to empty it, so the host has to count them or let a program throw them away."""
    b, rng = cores.bench_chip(), random.Random(7)
    spi_setup(b, ((1, 0), (2, 1), (3, 3)), True)
    was, bits, frames = [0], [], []

    def target(s):
        clk, data, cs = (s.uo_out >> i & 1 for i in (1, 2, 3))
        if cs and bits:
            frames.append(bits[:])
            bits.clear()
        elif not cs and clk and not was[0]:
            bits.append(data)
        was[0] = clk
    b.every_clock.append(target)
    dirty = assemble("more: jmp !txavail end\npull\nld x 7\nbit: out l2 tsr\njmp x-- bit\njmp more\nend: halt")     # lane 2 has no pin
    for k in range(0, 1100, 7):
        for queued, clean in ((1, False), (2, False), (2, True)):
            frames.clear()
            words = [rng.randrange(256) for _ in range(queued)]
            for w in words:
                b.write(R.eng(3, R.E_TXFIFO), w)
            b.clock(k)
            b.write(R.eng(3, R.E_CTRL), 0)
            pins = b.sim.uo_out
            for _ in range(5):
                b.clock(30)
                assert (b.sim.uo_out ^ pins) & 0b1110 == 0, "a stopped engine moves its pins"
            assert all(len(f) == 8 for f in frames), "the stop itself ended the frame"
            left = b.read(R.eng(3, R.E_STATUS)) >> 8 & 7
            b.write(R.eng(3, R.E_PC), 0b1110)
            b.clock(5)
            if clean:
                b.write(R.BANK_BASE + 3 * 32, dirty.words)
                b.write(R.eng(3, R.E_CTRL), 3)
                b.clock(1500)
                assert not b.read(R.eng(3, R.E_CTRL)) & 1
                b.write(R.BANK_BASE + 3 * 32, assemble(basic.SPI_CONTROLLER).words)
                left = 0
            frames.clear()
            new = rng.randrange(256)
            b.write(R.eng(3, R.E_TXFIFO), new)
            b.write(R.eng(3, R.E_CTRL), 3)
            b.clock(2600)
            got = [int("".join(map(str, f)), 2) if len(f) == 8 else None for f in frames]
            assert got == words[queued - left:] + [new], (k, queued, clean)


# ---- CAN --------------------------------------------------------------------------------------------

def can_answers(broken=False):
    """The third-party core asks eight times. Returns [(core acknowledged the answer, bits since the end of the request)]."""
    b = cores.bench("bench_can", ["can/RTL/can_top.v", "can/RTL/can_level_packet.v", "can/RTL/can_level_bit.v"])
    asked, answer = can.Frame(0x456, b"\x12\x34\x56\x78"), can.Frame(0x7E8, b"\x04\x41\x0C\x1A\xF8\xAA\xAA\xAA")

    class Bus:
        def __init__(self, *_):
            pass
    clear = next(x for x in can_fw.NODE.split("\n        ldi") if "wakes us like" in x)
    node = can_fw.NODE.replace("\n        ldi" + clear.split("        andi")[0].rstrip(" "), "\n") if broken else can_fw.NODE
    assert broken == (node != can_fw.NODE)
    with cores.borrowed(can_fw, b, CanBus=Bus, NODE=node, OBD_REQUEST=asked, OBD_ANSWER=answer) as dut:
        cores.run(can_fw.start_node(dut, 500_000))
    b.clock(1440)
    b.record(can=lambda s: s.wire_can)
    out = []
    for i in range(8):
        b.waves["can"][:] = [(b.ns, 1)]
        b.sim.tx_data, b.sim.tx_valid = 0x12345678, 1
        b.until(lambda s: s.tx_ready, 1000)
        b.clock()
        b.sim.tx_valid = 0
        b.clock(60000 + 37 * i)
        first, second = can.decode(b.waves["can"][1:], 500_000)[:2]
        assert (first.frame, first.acked, second.frame) == (asked, True, answer)
        out.append((second.acked, (second.start_ns - first.start_ns) / 2000 - len(first.frame.wire())))
    return out


def test_can_waits_between_frames():
    """i.MX RT1050, ERR005829 and ERR006032, are about requests that fall into the moment around the end of another frame. Ours started its
    second answer 1.5 bits after a frame where the standard asks for 3; the other node then refused it and it went out again. The cause was
    an old interrupt of our own sender, taken for the end of the frame."""
    now = can_answers()
    assert all(acked and gap > 2.95 for acked, gap in now), now
    before = can_answers(broken=True)
    assert sum(not acked and gap < 2 for acked, gap in before) >= 6, before         # control


# ---- registers and CRC ------------------------------------------------------------------------------

def test_crc_with_any_polynomial():
    """STM32F405, 2.12.3: the CRC is wrong for even polynomials. Any width, half of them even; long division as in a text book."""
    b, rng = cores.bench_chip(), random.Random(3)
    for n in range(300):
        width, reflected, lsb = rng.randint(1, 32), rng.getrandbits(1), rng.getrandbits(1)
        poly = rng.getrandbits(width) & ~1 | n % 2
        crc = rng.getrandbits(width)
        b.write(R.glob(R.CRC0), [width - 1 | reflected << 5 | lsb << 10, poly & 0xFFFF, poly >> 16, 0, 0, crc & 0xFFFF, crc >> 16])
        for v in [rng.randrange(256) for _ in range(rng.randint(1, 6))]:
            b.write(R.glob(R.CRC0) + 7, v)
            for i in range(8):
                bit = v >> (i if lsb else 7 - i) & 1
                if reflected:
                    crc = crc >> 1 ^ (poly if (crc ^ bit) & 1 else 0)
                else:
                    crc = crc << 1 & (1 << width) - 1 ^ (poly if crc >> width - 1 & 1 ^ bit else 0)
        low, high = b.read(R.glob(R.CRC0) + 5, 2)
        assert high << 16 | low == crc, (n, width, hex(poly))


def test_registers_read_back_at_once():
    """STM32F405, 2.14.6 and 2.16.6, and i.MX RT1050, ERR050606: a register read right after it was written gives an old value, and of two
    writes in a row the second is lost. For the host and, without a clock wasted, for the byte-engine."""
    spec = tomllib.load(open(os.path.join(HERE, "../../sw/braavos/spec.toml"), "rb"))
    registers = {}
    for block in spec["blocks"].values():
        for n in range(block.get("count", 1)):
            for r in block["regs"]:
                if all(f[3] == "rw" for f in r["fields"]):
                    mask = sum((1 << high + 1) - (1 << low) for _, high, low, *_ in r["fields"])
                    for k in range(r.get("count", 1)):
                        registers[block["base"] + n * block.get("stride", 0) + r["at"] + k * r.get("step", r.get("stride", 1))] = mask
    assert len(registers) > 90
    b, rng = cores.bench_chip(), random.Random(4)
    order = list(registers.items())
    for _ in range(3):
        rng.shuffle(order)
        for at, mask in order:
            first, second = rng.getrandbits(16), rng.getrandbits(16)
            b.write(0x8000 + at, first)
            b.write(0x8000 + at, second)
            assert (b.read(0x8000 + at) ^ second) & mask == 0, hex(at)
    for i in range(0, len(order), 6):
        text, want = "li r4, 256\n", []
        for j, (at, mask) in enumerate(order[i:i + 6]):
            first, second = rng.getrandbits(16), rng.getrandbits(16)
            text += f"li r1, {first}\nli r2, {second}\nout r1, {at}\nout r2, {at}\nin r3, {at}\nst r3, [r4+{j}]\n"
            want.append((mask, second & mask))
        b.write(R.glob(R.G_CTRL), 0x600)
        b.write(R.SRAM_BASE, basm(text + "halt")[0])
        b.write(R.glob(R.G_CTRL), 0x100)
        b.clock(1500)
        got = b.read(R.SRAM_BASE + 256, 6)
        assert [g & m for g, (m, _) in zip(got, want)] == [w for _, w in want]


@pytest.mark.parametrize("command", [1, 3])
def test_start_at_any_moment(command):
    """PIC32CK, 2.12.4: starting or stopping gets stuck. STM32L433, 2.16.1: no new transfer can begin. Start (1) or restart (3) is written
    on every clock around the moment at which the program halts itself."""
    b, div = cores.bench_chip(), 60
    b.write(R.eng(0, R.E_PC), 15)
    b.setup_engine(0, assemble("set l0=0 [3]\nset l0=1 [3]\nhalt"), div=div, lanecfg=R.lane_cfg({0: {"oe"}}))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    b.clock(10)
    seen = [0, 1]

    def pulses(s):
        level = s.uo_out & 1
        seen[0] += seen[1] and not level
        seen[1] = level
    b.every_clock.append(pulses)
    counts = []
    for k in range(700):
        seen[0] = 0
        b.write(R.eng(0, R.E_CTRL), 1)
        b.clock(k)
        b.write(R.eng(0, R.E_CTRL), command)
        b.clock(700)
        counts.append(seen[0])
        assert not b.read(R.eng(0, R.E_CTRL)) & 1
        b.write(R.eng(0, R.E_CTRL), 1)
        b.clock(700)
        assert seen[0] == counts[-1] + 1, "the engine does not start again"
    assert counts == sorted(counts) and set(counts) <= ({1, 2} if command == 1 else {2})       # a start is ignored while it still runs
