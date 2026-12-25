# SPDX-License-Identifier: Apache-2.0
"""BRAAVOS lab tests: waveform recorder, player and fault injector, judged by code outside the chip
(per-clock pin samples, the line models in protocols/, and sigrok where it has a decoder)."""

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from braavos import lab as L
from protocols import can, usb_ls
from protocols.line import from_lsb_first
from wire import Recorder

CLK = 16.668
UIO = [R.uio(i) for i in range(8)]


class Lab:
    def __init__(self, h):
        self.h = h

    async def w(self, reg, words):
        await self.h.write(L.lab(reg), words)

    async def cmd(self, bits):
        await self.w(L.L_CMD, bits)

    async def stat(self):
        return await self.h.read(L.lab(L.L_STAT))

    async def wait(self, bit, value=1, tries=400):
        for _ in range(tries):
            if bool(await self.stat() & bit) == bool(value):
                return
        raise AssertionError(f"status bit {bit:#x} never became {value}: {await self.stat():#x}")

    async def record(self, sources, trig=None, post=1023):
        await self.w(L.L_SEL, L.channels(sources))
        await self.w(L.L_RSEQ, trig or L.seq())
        await self.w(L.L_POST, post)
        await self.cmd(L.REC)

    async def trace(self):
        """Stop (harmless if it stopped by itself) and read the recording: (entries, trigger entry)."""
        await self.cmd(L.REC_STOP)
        st = await self.stat()
        assert not st & L.S_RECORDING and st & L.S_REC_DONE
        wptr, trig = await self.h.read(L.lab(L.L_WPTR)), await self.h.read(L.lab(L.L_TRIG))
        n = L.TRACE_WORDS if st & L.S_WRAPPED else wptr
        mem = await self.h.read(L.TRACE_BASE, n)
        if n == 1:
            mem = [mem]
        words, addrs = L.unroll(mem + [0] * (L.TRACE_WORDS - n), wptr, st & L.S_WRAPPED)
        out, idx = L.decode(words)
        at = [k for k, i in enumerate(idx) if addrs[i] == trig]
        return out, (at[0] if st & L.S_TRIGGERED and at else None)

    async def fault(self, kind, seq, pins=(), width=1, engine=0, play=False):
        await self.w(L.L_FSEQ, seq + [L.act(kind, engine, play), sum(1 << p for p in pins), width])
        await self.cmd(L.ARM)

    async def load(self, words, addr=0, pins=range(8), od=0xFF):
        await self.h.write(L.TRACE_BASE + addr, words)
        await self.w(L.L_PADDR, [addr, len(words), sum(1 << p for p in pins), od])
        await self.cmd(L.LOAD)


class Watch:
    """The pins as they are just before every rising clock edge."""

    def __init__(self, dut):
        self.dut, self.uio, self.oe, self.out = dut, [], [], []
        cocotb.start_soon(self._run())

    async def _run(self):
        while True:
            await RisingEdge(self.dut.clk)
            self.uio.append(int(self.dut.uio_in.value))
            self.oe.append(int(self.dut.uio_oe.value))
            self.out.append(int(self.dut.uio_out.value))
            assert not (self.oe[-1] & self.out[-1] & self.od_mask), "open-drain pin driven high"

    od_mask = 0


def per_clock(trace):
    out = []
    for (t, lev), (t2, _) in zip(trace, trace[1:]):
        out += [lev] * (t2 - t)
    return out + [trace[-1][1]]


def find(small, big):
    """Every place where `small` occurs in `big`."""
    b, s = bytes(big), bytes(small)
    at, i = [], b.find(s)
    while i >= 0:
        at.append(i)
        i = b.find(s, i + 1)
    return at


async def pull(dut, values):
    """Pull the uio pins, one value per clock, away from the active edge."""
    for v in values:
        await FallingEdge(dut.clk)
        dut.uio_ext_low.value = v


# ---------------------------------------------------------------------------------------------
# Recorder
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_record_every_clock(dut):
    """700 clocks with a change on almost every one, then mixed activity: nothing is lost or moved."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    rng = random.Random(1)
    await lab.record(UIO)
    await ClockCycles(dut.clk, 20)
    first = len(w.uio)
    await pull(dut, [rng.getrandbits(8) for _ in range(700)])
    for _ in range(60):
        await pull(dut, [rng.getrandbits(8)] * rng.choice([1, 2, 3, 250, 254, 255, 256, 257, 511, 700]))
    trace, trig = await lab.trace()
    seen = per_clock(trace)
    assert trig == 0
    assert len(find(seen, w.uio)) == 1
    assert len(seen) > 700 + 60 and find(seen, w.uio)[0] < first
    changes = sum(a != b for a, b in zip(w.uio, w.uio[1:]))
    assert changes > 750


@cocotb.test()
async def test_long_silence(dut):
    """A gap longer than one gap word can hold (65,025 clocks) is still exact."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    await lab.record(UIO)
    await pull(dut, [1] * 5 + [2] * 3 + [0] * 66_000 + [4] * 2 + [8])
    trace, _ = await lab.trace()
    assert len(find(per_clock(trace), w.uio)) == 1
    assert max(b[0] - a[0] for a, b in zip(trace, trace[1:])) > 65_025
    assert await h.read(L.lab(L.L_WPTR)) < 12


@cocotb.test()
async def test_pretrigger_on_i2c_stop(dut):
    """Ring recording stops 20 words after an I2C STOP and keeps what came before it."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    await lab.w(L.L_MA_LEV, L.match({1: 1}, rise=[0]))             # SDA (0) rises while SCL (1) is high
    await lab.record(UIO, L.seq(after=L.EV_A), post=20)
    rng = random.Random(2)
    noise = [(rng.getrandbits(6) << 2) | 2 for _ in range(1500)]   # SCL low, SDA free
    await pull(dut, noise)
    assert not await lab.stat() & L.S_TRIGGERED
    await pull(dut, [2, 3, 3, 1, 1, 0])                            # SCL up, then SDA up: STOP
    stop = len(w.uio)
    await pull(dut, [(rng.getrandbits(6) << 2) | 2 for _ in range(300)])
    trace, trig = await lab.trace()
    assert await lab.stat() & L.S_WRAPPED
    seen = per_clock(trace)
    (k,) = find(seen, w.uio)
    assert trig is not None and len(trace) - 1 - trig == 20 and trig > 950
    moment = k + trace[trig][0]
    assert 0 <= moment - stop <= 6, moment - stop


@cocotb.test()
async def test_own_pins_line_up_with_inputs(dut):
    """The chip's outputs are recorded with the same delay as inputs: uo[0] tied to ui[0] outside reads equal."""
    h = await reset(dut)
    lab = Lab(h)
    prog = assemble(".wrap_target\nout l0 0 [2]\nout l0 1\n.wrap")
    await h.setup_engine(0, prog, div=3, lanecfg=R.lane_cfg({0: {"oe"}}))
    for pin in (R.uo(0), R.uio(0)):
        await h.write(R.glob(R.G_PINSEL) + pin, R.pinsel(0, 0))
    await h.write(R.glob(R.G_CTRL), 1)
    await lab.record([R.uo(0), R.uio(0)], post=100)
    await lab.wait(L.S_REC_DONE)
    trace, _ = await lab.trace()
    assert len(trace) == 101 and {v & 3 for _, v in trace} == {0, 3}
    assert {b[0] - a[0] for a, b in zip(trace[2:], trace[3:])} == {9, 3}


# ---------------------------------------------------------------------------------------------
# Player
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_play_every_clock(dut):
    """Back-to-back one-clock words, long gaps and an end word come out exact, open drain."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    w.od_mask = 0xFF
    rng = random.Random(3)
    tr = [(1, rng.getrandbits(8)) for _ in range(300)]
    tr += [(rng.choice([1, 1, 2, 254, 255, 256, 510, 511, 900]), rng.getrandbits(8)) for _ in range(120)]
    await lab.load(L.encode(tr) + [0])
    await ClockCycles(dut.clk, 50)
    assert w.uio[-1] == 0xFF and w.oe[-1] == 0
    await lab.cmd(L.GO)
    await lab.wait(L.S_PLAY_DONE, tries=3000)
    want = []
    for (_, lev), (gap, _) in zip(tr, tr[1:]):
        want += [lev] * gap
    assert len(find(want + [tr[-1][1]], w.uio)) == 1
    await lab.cmd(L.PLAY_STOP)
    await ClockCycles(dut.clk, 4)
    assert w.oe[-1] == 0


@cocotb.test()
async def test_record_then_replay(dut):
    """A recording is played back without touching a word: the pins repeat it clock for clock."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    rng = random.Random(4)
    await lab.record(UIO)
    act = [v for _ in range(150) for v in [rng.getrandbits(8)] * rng.choice([1, 2, 5, 40, 300])]
    await pull(dut, act + [0])
    trace, _ = await lab.trace()
    seen = per_clock(trace)
    n = await h.read(L.lab(L.L_WPTR))
    await lab.w(L.L_PADDR, [0, n, 0xFF, 0xFF])
    start = len(w.uio)
    await lab.cmd(L.LOAD | L.GO)
    await lab.wait(L.S_PLAY_DONE, tries=3000)
    assert len(find(seen, w.uio[start:])) == 1


# ---------------------------------------------------------------------------------------------
# Trace memory as byte-engine memory
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_byte_engine_uses_trace_memory(dut):
    """The byte-engine reads the trace while it is being written at one word per clock: it only waits,
    no recorded change is lost. The same memory holds its data when nothing records."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    words, _ = basm("""
        li   r1, 0x0400
        li   r4, 0x07F0
        ldi  r3, 100
loop:   ld   r2, [r1+0]
        add  r5, r2
        st   r5, [r4+1]             ; a word the recorder does not reach
        addi r3, r3, -1
        bne  loop
        st   r5, [r4+0]
        halt
    """)
    await h.write(R.SRAM_BASE, words)
    await h.write(L.TRACE_BASE, 0)
    rng = random.Random(5)
    await lab.record(UIO)
    await h.write(R.glob(R.G_CTRL), 0x100)
    first = len(w.uio)
    burst = []
    while len(burst) < 900:                                    # 40 clocks of changes, then a pause
        burst += [rng.getrandbits(8) for _ in range(40)] + [rng.getrandbits(8)] * 10
    await pull(dut, burst)
    trace, _ = await lab.trace()
    assert len(find(per_clock(trace), w.uio)) == 1 and w.uio[first:first + 900] != [0xFF] * 900
    while await h.read(R.glob(R.G_CTRL)) & 0x100:
        pass
    word0 = await h.read(L.TRACE_BASE)
    assert await h.read(L.TRACE_BASE + 0x3F0) == word0 * 100 & 0xFFFF
    assert not await lab.stat() & L.S_LOST


# ---------------------------------------------------------------------------------------------
# Pin faults
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_pin_fault_kinds_and_latency(dut):
    """Each pin fault, on a push-pull square wave and an open-drain one: exact start, width and level."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    w.od_mask = 0b10
    prog = assemble(".wrap_target\nset l0=0 l1=0 [7]\nset l0=1 l1=1 [7]\n.wrap")
    await h.setup_engine(0, prog, div=5, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"od"}}))
    await h.write(R.glob(R.G_PINSEL) + R.uio(0), [R.pinsel(0, 0), R.pinsel(0, 1)])
    await h.write(R.glob(R.G_CTRL), 1)
    await lab.w(L.L_SEL, L.channels(UIO))
    await lab.w(L.L_MA_LEV, L.match(rise=[0]))
    delay, width = 50, 7                       # 50 clocks after the rise is inside the low half
    for in_low in (True, False):
        d = delay if in_low else 5
        for kind in (L.LOW, L.HIGH, L.INVERT, L.RELEASE, L.HOLD):
            begin = len(w.uio)
            await lab.fault(kind, L.seq(L.EV_A, delay=d), pins=[0, 1], width=width)
            await lab.wait(L.S_FAULT)
            await lab.wait(L.S_FAULT_ON, 0)
            await ClockCycles(dut.clk, 200)
            clean = [0b11 if (i // 40) % 2 == 0 else 0 for i in range(80)]
            pins = [v & 3 for v in w.uio[begin:]]
            k = next(i for i in range(1, len(pins)) if pins[i - 1] == 0 and pins[i] == 3)
            pins = pins[k:]
            normal = 0 if in_low else 3
            want = {L.LOW: 0, L.HIGH: 3 if not in_low else 0b11, L.INVERT: 3 - normal,
                    L.RELEASE: 3, L.HOLD: normal}[kind]
            diff = [i for i, v in enumerate(pins) if v != clean[i % 80]]
            if want == normal:
                assert not diff, (kind, diff)
            else:
                assert len(diff) == width and diff[-1] - diff[0] == width - 1, (kind, in_low, diff)
                assert all(pins[i] == want for i in diff)
                # pin edge -> fault: 2 synchroniser, 2 matcher, 1 injector clocks, plus the delay asked for
                assert diff[0] % 80 == 5 + d, (diff[0] % 80, d)
            assert await h.read(L.lab(L.L_FCOUNT)) >= 1


@cocotb.test()
async def test_hold_delays_an_edge(dut):
    """Holding a pin across its edge moves that one edge and nothing else (a timing fault)."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    prog = assemble(".wrap_target\nset l0=0 [7]\nset l0=1 [7]\n.wrap")
    await h.setup_engine(0, prog, div=5, lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(0, 0))
    await h.write(R.glob(R.G_CTRL), 1)
    await lab.w(L.L_SEL, L.channels(UIO))
    await lab.w(L.L_MA_LEV, L.match(rise=[0]))
    begin = len(w.uio)
    await lab.fault(L.HOLD, L.seq(L.EV_A, delay=30), pins=[0], width=13)   # from clock 35 to 48
    await lab.wait(L.S_FAULT)
    await ClockCycles(dut.clk, 300)
    edges, last = [], None
    for i, v in enumerate(w.uio[begin:]):
        if last is not None and v & 1 != last:
            edges.append(i)
        last = v & 1
    gaps = [b - a for a, b in zip(edges, edges[1:])]
    assert sorted(set(gaps)) == [32, 40, 48] and gaps.count(48) == 1 and gaps.count(32) == 1


@cocotb.test()
async def test_stuck_until_cleared_and_unowned_pin(dut):
    """Width 0 holds a fault until it is cleared. A pin no engine owns can be pulled low, never driven high."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    w.od_mask = 0xFF
    await lab.fault(L.LOW, L.seq(), pins=[4], width=0)
    await ClockCycles(dut.clk, 500)
    assert w.uio[-1] == 0xEF
    await lab.cmd(L.CLEAR)
    await ClockCycles(dut.clk, 5)
    assert w.uio[-1] == 0xFF and w.oe[-1] == 0
    for kind in (L.HIGH, L.HOLD, L.RELEASE):
        await lab.fault(kind, L.seq(), pins=range(8), width=20)
        await ClockCycles(dut.clk, 60)
        assert all(o == 0 for o in w.oe[-60:])


# ---------------------------------------------------------------------------------------------
# Protocol faults
# ---------------------------------------------------------------------------------------------

CODED_TX = "wait txavail\n.wrap_target\nout l0 tsr crc\n.wrap"   # one instruction per bit, stuffing in hardware
CAN_BIT = 120                                         # 500 kbit/s at 60 MHz

FEED = """
; Copy r2 words from 0x100 to engine 0's TX FIFO, then stop.
        li   r1, 0x100
        ldi  r2, COUNT
loop:   in   r3, 0x0B               ; engine 0 status
        andi r3, 0x40
        bne  loop                   ; FIFO full
        ld   r4, [r1+0]
        out  r4, 0x0C
        addi r1, r1, 1
        addi r2, r2, -1
        bne  loop
        halt
"""


async def send_coded(dut, h, words, clocks, pick):
    """Send FIFO words through engine 0 at full rate from the byte-engine; returns what the pins did."""
    rec = Recorder(dut.uo_out, pick)
    await h.write(R.SRAM_BASE + 0x100, words)
    await h.write(R.SRAM_BASE, basm(FEED, consts={"COUNT": len(words)})[0])
    await h.write(R.eng(0, R.E_CTRL), 3)
    await h.write(R.glob(R.G_CTRL), 0x500)
    await ClockCycles(dut.clk, clocks)
    await h.write(R.eng(0, R.E_CTRL), 0)
    rec.task.cancel()
    # In a gate-level netlist two pins that switch together do so one after the other at the same instant
    return [e for e, after in zip(rec.wave, rec.wave[1:] + [(None, None)]) if e[0] != after[0]]


async def can_setup(dut):
    h = await reset(dut)
    await h.setup_engine(0, assemble(CODED_TX), div=CAN_BIT,
                         shift=R.shift_cfg(tx_bits=5, tx_lsb=False, autopush=False),
                         code=R.code_cfg(stuff_n=5, tx_stuff=True), lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    await h.write(R.glob(R.CRC0), [14 | (1 << 6), 0x4599, 0, 0, 0, 0, 0])       # taps engine 0 TX
    return h, Lab(h)


async def can_send(dut, h, frame):
    """The frame up to the CRC delimiter as unstuffed bits, five per word; the chip adds the stuff bits."""
    bits = frame.unstuffed() + [1]
    assert len(bits) % 5 == 0
    words = [int("".join(map(str, bits[i:i + 5])), 2) for i in range(0, len(bits), 5)]
    await h.write(R.glob(R.CRC0) + 5, [0, 0])
    wave = await send_coded(dut, h, words, CAN_BIT * (len(bits) + 40), lambda v: v & 1)
    return can.decode(wave, 60e6 / 1.00008 / CAN_BIT)[0]


def stuffed_frame():
    """A frame with several stuff bits."""
    return can.Frame(0x01F, bytes([0x00, 0xFF, 0x12, 0x00, 0xF8]))


@cocotb.test()
async def test_can_bad_crc_and_bad_stuffing(dut):
    """The same CAN frame sent clean, with one data bit wrong under a right-looking stuffing (bad CRC), and with
    a broken stuff bit. The judge is the project's CAN model, whose CRC is checked against published values."""
    h, lab = await can_setup(dut)
    f = stuffed_frame()
    got = await can_send(dut, h, f)
    assert got.errors == [] and got.frame == f
    # the CRC unit saw the frame through the CRC sequence and the delimiter; compare it with the faulty runs
    clean_crc = await h.read(R.glob(R.CRC0) + 5)

    # data bit number n (0 = start of frame) is inverted
    for n in (19 + 3, 19 + 20, 40 + 19):
        await lab.fault(L.FLIP_BITS, L.seq(count=n, of=L.ev_tx_bit(0)), engine=0)
        got = await can_send(dut, h, f)
        assert got.errors == ["CRC error"], got.errors
        want = f.unstuffed()
        rx = int.from_bytes(got.frame.data, "big") ^ int.from_bytes(f.data, "big")
        if 19 <= n < 59:
            assert rx == 1 << (39 - (n - 19)), hex(rx)
        assert want and await h.read(R.glob(R.CRC0) + 5) == clean_crc, "the chip's CRC must see the true bits"

    # the k-th stuff bit gets the level of the bits before it: six equal bits
    for k in (0, 2):
        await lab.fault(L.BAD_STUFF, L.seq(count=k, of=L.ev_tx_stuff(0)), engine=0)
        got = await can_send(dut, h, f)
        assert len(got.errors) == 1 and got.errors[0].startswith("stuff error"), got.errors
    # and the next frame is clean again without any clean-up
    got = await can_send(dut, h, f)
    assert got.errors == [] and got.frame == f


@cocotb.test()
async def test_usb_coded_faults_under_nrzi(dut):
    """USB low-speed coding (NRZI, six-ones stuffing, D+/D-): bad CRC16 and a seventh one."""
    h = await reset(dut)
    lab = Lab(h)
    await h.setup_engine(0, assemble(CODED_TX), div=40, shift=R.shift_cfg(tx_bits=8, autopush=False),
                         code=R.code_cfg(tx="nrzi", stuff_n=6, ones_only=True, tx_stuff=True),
                         lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}), sscfg=4)
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), [R.pinsel(0, 0), R.pinsel(0, 1)])
    packet = usb_ls.data("DATA1", bytes([0xFF, 0xFF, 0x01, 0x7E]))

    async def send():
        await h.write(R.eng(0, 15), 0b0010)                         # idle J: D+ low, D- high
        got = await send_coded(dut, h, [0x80] + list(packet), 40 * 150, lambda v: v & 3)
        assert {v for _, v in got[1:]} == {1, 2}, "D+ and D- must stay opposite"
        wave = got[1:] if got[1][1] == 1 else got[2:]               # from the first K
        bits = []
        for (t, _), (t2, _) in zip(wave, wave[1:]):
            bits += [0] + [1] * (round((t2 - t) / (40 * CLK)) - 1)
        bits += [0]                                                 # last edge; trailing ones cannot be seen
        return bits

    def judge(bits):
        out, errors = usb_ls.destuff(bits)
        n = 8 * (len(packet) + 1)
        out += [1] * (n - len(out))
        return from_lsb_first(out[8:n]), errors

    raw, errors = judge(await send())
    assert raw == packet and errors == [] and usb_ls.check_bytes(raw) == []
    await lab.fault(L.FLIP_BITS, L.seq(count=16 + 26, of=L.ev_tx_bit(0)))
    raw, errors = judge(await send())
    assert errors == [] and usb_ls.check_bytes(raw) == ["bad CRC16"], (raw, errors)
    await lab.fault(L.BAD_STUFF, L.seq(count=1, of=L.ev_tx_stuff(0)))
    raw, errors = judge(await send())
    assert len(errors) == 1 and errors[0].startswith("seven 1s"), errors


class I2C:
    """I2C controller that honours clock stretching, for SDA on uio0 and SCL on uio1. Logs SCL low times."""

    def __init__(self, dut, quarter=38):
        self.dut, self.q, self.low, self.scl_low = dut, quarter, 0, []

    def _drive(self, line, level):
        self.low = self.low & ~(1 << line) if level else self.low | (1 << line)
        self.dut.uio_ext_low.value = self.low

    def _read(self, line):
        return (int(self.dut.uio_in.value) >> line) & 1

    async def _wait(self, n=1):
        await ClockCycles(self.dut.clk, self.q * n)

    async def _clock(self, sda):
        self._drive(0, sda)
        await self._wait(2)
        self._drive(1, 1)
        extra = 0
        await ClockCycles(self.dut.clk, 1)
        while not self._read(1):
            await ClockCycles(self.dut.clk, 1)
            extra += 1
        self.scl_low.append(extra)
        await self._wait()
        v = self._read(0)
        await self._wait()
        self._drive(1, 0)
        await self._wait()
        return v

    async def write(self, data):
        """START, bytes, STOP. Returns the acknowledge of each byte; stops at the first refusal."""
        self._drive(0, 1), self._drive(1, 1)
        await self._wait(4)
        self._drive(0, 0)
        await self._wait()
        self._drive(1, 0)
        await self._wait()
        acks = []
        for b in data:
            for i in range(7, -1, -1):
                await self._clock((b >> i) & 1)
            acks.append(await self._clock(1) == 0)
            if not acks[-1]:
                break
        self._drive(0, 0)
        await self._wait()
        self._drive(1, 1)
        await self._wait()
        self._drive(0, 1)
        await self._wait(2)
        return acks


I2C_TARGET = """
idle:   wait high l0
        wait fall l1
        clr reflex rx
byte:   ld x 7
abit:   wait rise l0
        in l1
        wait fall l0
        jmp x-- abit
        out l1 reflex
        wait rise l0
        wait fall l0
        out l1 1
        jmp !reflex idle
        jmp byte
"""


async def i2c_target(dut):
    """Engine 2 is a target at 0x50 that acknowledges its address and every byte after it."""
    h = await reset(dut)
    await h.setup_engine(2, assemble(I2C_TARGET), div=1,
                         shift=R.shift_cfg(rx_bits=8, rx_lsb=False, autopull=False),
                         lanecfg=R.lane_cfg({1: {"od"}}), lanein0=R.lane_in(R.uio(1), R.uio(0)))
    await h.write(R.eng(2, R.E_REFLEX), R.reflex(count=8, mask=0xFE, match=0xA0, value=0))
    await h.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(2, 1))
    await h.write(R.glob(R.G_CTRL), 0b0100)
    lab = Lab(h)
    await lab.w(L.L_SEL, L.channels(UIO))
    await lab.w(L.L_MA_LEV, L.match({1: 1}, fall=[0]) + L.match(fall=[1]))       # A: START, B: SCL falls
    return h, lab


@cocotb.test()
async def test_i2c_stretch_and_nack(dut):
    """Clock stretch by an exact time at a chosen bit, and a refused acknowledge, on a running I2C target whose
    program knows nothing about it. SCL belongs to no engine."""
    h, lab = await i2c_target(dut)
    bus = I2C(dut)

    async def write(data):
        await h.write(R.eng(2, R.E_CTRL), 3)       # this small target does not look for STOP: start it afresh
        return await bus.write(data)

    assert await write([0xA0, 0x12, 0x34]) == [True] * 3
    assert max(bus.scl_low) == 0

    # After START, the 14th falling SCL edge begins the 14th bit; hold SCL low for 5000 clocks from there
    bus.scl_low = []
    await lab.fault(L.LOW, L.seq(L.EV_A, 14, L.EV_B), pins=[1], width=5000)
    assert await write([0xA0, 0x12, 0x34]) == [True] * 3
    late = [i for i, v in enumerate(bus.scl_low) if v]
    assert late == [13], late                          # clocks are numbered from 0
    # low from 5 clocks after the edge; the controller lets go 3 quarter periods after it
    assert abs(bus.scl_low[13] - (5000 + 5 - 3 * bus.q)) <= 2, bus.scl_low[13]

    # Let go of SDA for the acknowledge of the second byte (falling edge 18 to 19)
    await lab.fault(L.RELEASE, L.seq(L.EV_A, 18, L.EV_B), pins=[0], width=4 * bus.q + 10)
    assert await write([0xA0, 0x12, 0x34]) == [True, False]
    assert await write([0xA0, 0x56]) == [True] * 2


@cocotb.test()
async def test_fault_is_on_the_recording(dut):
    """Record an I2C write and the glitch injected into it: the fault channel marks its exact clocks."""
    h, lab = await i2c_target(dut)
    bus = I2C(dut)
    await lab.record([R.uio(0), R.uio(1), L.SRC_FAULT], L.seq(L.EV_FAULT), post=1000)
    await lab.w(L.L_MA_LEV, L.match({1: 1}, fall=[0]) + L.match(rise=[1]))
    await lab.fault(L.LOW, L.seq(L.EV_A, 1, L.EV_B, delay=20), pins=[0], width=3)   # first bit is a 1
    w = Watch(dut)
    await bus.write([0xA0])
    trace, trig = await lab.trace()
    on = [t for t, v in trace if v & 4]
    off = [t for t, v in trace if not v & 4 and t > on[-1]][0]
    assert off - on[0] == 3
    assert trig is not None and 0 <= on[0] - trace[trig][0] <= 5
    glitch = [v & 1 for t, v in trace if on[0] <= t < off]
    assert set(glitch) == {0}
    seen = [v & 3 for v in per_clock(trace)]
    assert len(find(seen, [v & 3 for v in w.uio])) <= 1


@cocotb.test()
async def test_reply_launched_by_event(dut):
    """The player starts a stored waveform a fixed number of clocks after a pin event, every time."""
    h = await reset(dut)
    lab, w = Lab(h), Watch(dut)
    w.od_mask = 0xFF
    await lab.w(L.L_SEL, L.channels(UIO))
    await lab.w(L.L_MA_LEV, L.match(fall=[7]))
    reply = [(1, 0xFE), (2, 0xFD), (1, 0xFC), (300, 0xFF)]
    seen = []
    for gap in (10, 333):
        await lab.load(L.encode(reply), pins=range(4))
        await lab.fault(L.NONE, L.seq(L.EV_A), play=True)
        await ClockCycles(dut.clk, gap)
        start = len(w.uio)
        await pull(dut, [0x80] * 20 + [0])
        await lab.wait(L.S_PLAY_DONE)
        await lab.cmd(L.PLAY_STOP)
        low = next(i for i, v in enumerate(w.uio[start:]) if not v & 0x80)
        seen.append([v & 0xF for v in w.uio[start + low:start + low + 320]])
    assert seen[0] == seen[1]
    first = next(i for i, v in enumerate(seen[0]) if v != 0xF)
    assert seen[0][first:first + 4] == [0xE, 0xE, 0xD, 0xC] and first <= 7, first


# ---------------------------------------------------------------------------------------------
# The chip runs a fault campaign alone
# ---------------------------------------------------------------------------------------------

GLITCH_HUNT = """
; Find the shortest low glitch on DUT_IN that the device under test reacts to.
; For width = 1, 2, 3 ... : arm one fault of that width, wait, look at channel 1 (the device's output).
LCMD = 0xC0
LLEV = 0xC3
FWID = 0xD5
MBOX = 0xB0
        ldi  r1, 1
        ldi  r6, 0x20               ; arm
next:   out  r1, FWID
        out  r6, LCMD
        ldi  r2, 40                 ; time for the device to answer
hold:   addi r2, r2, -1
        bne  hold
        in   r3, LLEV
        andi r3, 2
        beq  found                  ; the device pulled its line low
        addi r1, r1, 1
        b    next
found:  out  r1, MBOX
        halt
"""


@cocotb.test()
async def test_chip_finds_a_glitch_filter_alone(dut):
    """Closed loop without the host: the byte-engine widens an injected glitch until an outside device reacts.
    Two devices, with filters of 3 and 11 clocks."""
    for limit in (3, 11):
        h = await reset(dut)
        lab = Lab(h)

        async def device():
            low = 0
            while True:
                await FallingEdge(dut.clk)
                low = low + 1 if not int(dut.uio_in.value) & 1 else 0
                if low >= limit:
                    dut.uio_ext_low.value = 2
        dev = cocotb.start_soon(device())
        await lab.w(L.L_SEL, L.channels(UIO))
        await lab.w(L.L_FSEQ, L.seq() + [L.act(L.LOW), 1, 1])
        words, _ = basm(GLITCH_HUNT)
        await h.write(R.SRAM_BASE, words)
        await h.write(R.glob(R.G_CTRL), 0x500)
        while not (await h.read(R.glob(R.MBOX_STAT))) & 0x80:
            pass
        assert await h.read(R.glob(R.MBOX)) == limit
        assert await h.read(L.lab(L.L_FCOUNT)) & 0xFF == limit
        dev.cancel()
        dut.uio_ext_low.value = 0
