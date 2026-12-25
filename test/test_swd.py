# SPDX-License-Identifier: Apache-2.0
"""Serial Wire Debug on BRAAVOS: listen, act as a debug target, act as the probe.

SWDIO is uio[0], open-drain with a pull-up. SWCLK is ui[0], or uo[0] when the chip is the probe."""

import random

import cocotb
from cocotb.triggers import ClockCycles

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from protocols import sigrok, swd
from wire import OpenDrain, Recorder, now, until

SWCLK, SWDIO = 0, 0                   # ui and uio pins
ZERO = 31                             # an input selection with no pin behind it, always 0
RX, DETECT, TX = 0, 1, 2              # engines
LOG = 32
HOLD = 5                              # ns from a rising edge to the target model's change of SWDIO

# The target changes SWDIO right after the rising edge, so reading the line after seeing the edge is
# too late. This follows the line while the clock is low, and takes the level from before the edge.
LISTEN = """
.wrap_target
        wait low l0
        jmp pin l1 one
zero:   jmp pin l0 got0
        jmp !pin l1 zero
        jmp pin l0 got0             ; it changed, but was the clock first?
one:    jmp pin l0 got1
        jmp pin l1 one
        jmp !pin l0 zero
got1:   in l3
.wrap
got0:   in l2
        jmp 0
"""
LOGGER = """
        li   r4, LOG
loop:   waitev 0x01
        in   r1, 0x0D
        st   r1, [r4]
        addi r4, r4, 1
        b    loop
"""


class ProbeModel:
    """Drives SWCLK into the chip and one end of SWDIO."""

    def __init__(self, host, pins, khz):
        self.host, self.pins, self.half = host, pins, 5e5 / khz

    async def clock(self, drive, target=None):
        """Clock levels out (None lets go); returns the line as read at each rising edge.

        `target` is a second model on the bus, for tests in which the chip only listens."""
        line = []
        for level in drive:
            self.host.set_input(SWCLK, 0)
            self.pins.drive("probe", SWDIO, level)
            await until(now() + self.half)
            line.append(self.pins.read(SWDIO))
            self.host.set_input(SWCLK, 1)
            if target:
                held = target.step(line[-1])
                await until(now() + HOLD)
                self.pins.drive("target", SWDIO, held)
            await until(now() + self.half - (HOLD if target else 0))
        return line


def session():
    """Connect, identify, power up, read the AP's ID register the way debuggers do."""
    return swd.connect() + swd.read(0, swd.DP_DPIDR) + swd.write(0, swd.DP_ABORT, 0x1E) + \
        swd.write(0, swd.DP_CTRL, 0x50000000) + swd.read(0, swd.DP_CTRL) + swd.write(0, swd.DP_SELECT, 0xF0) + \
        swd.read(1, 0xC) + swd.read(0, swd.DP_RDBUFF)


SESSION_DATA = [0x2BA01477, 0x1E, 0x50000000, 0xF0000000, 0xF0, 0, 0x24770011]


def check_session(line):
    got = swd.decode(line)
    assert got[:2] == ["RESET", "RESET"]
    assert [(t.ack, t.data, t.errors) for t in got[2:]] == [(swd.OK, d, []) for d in SESSION_DATA], got


@cocotb.test()
@cocotb.parametrize(khz=[1000, 5000])
async def test_swd_listen(dut, khz):
    """The chip logs SWDIO at every clock; the log gives back every transfer."""
    h = await reset(dut)
    await h.setup_engine(0, assemble(LISTEN), div=1, shift=R.shift_cfg(rx_bits=16, autopull=False),
                         lanein0=R.lane_in(R.ui(SWCLK), R.uio(SWDIO)),
                         lanein1=R.lane_in(ZERO, ZERO), lanecfg=R.lane_cfg({3: {"inv_in"}}))
    code, _ = basm(LOGGER, consts={"LOG": LOG})
    await h.write(R.SRAM_BASE, code)
    await h.write(R.glob(R.G_CTRL), 0x101)
    drive = session()
    drive += [0] * (-len(drive) % 16)
    line = await ProbeModel(h, OpenDrain(dut), khz).clock(drive, swd.Target())
    await ClockCycles(dut.clk, 100)
    log = await h.read(R.SRAM_BASE + LOG, len(drive) // 16)
    got = [(w >> i) & 1 for w in log for i in range(16)]
    assert got == line
    check_session(got)


# ---------------------------------------------------------------------------------------------
# Act as a target
# ---------------------------------------------------------------------------------------------

# Finds the start bit, then takes every bit until the byte-engine restarts it for the next transfer
TARGET_RX = """
start:  wait rise l0
        jmp !pin l1 start
        in l1
.wrap_target
        wait rise l0
        in l1
.wrap
"""
# Reports a line reset: 50 ones or more, then a 0
TARGET_RESET = """
.wrap_target
top:    ld x 49
one:    wait rise l0
        jmp !pin l1 top
        jmp x-- one
more:   wait rise l0
        jmp pin l1 more
        push
.wrap
"""
# Changes SWDIO after rising edges, and lets go after the last bit
TARGET_TX = """
.wrap_target
        wait txavail
bit:    wait rise l0
        out l1 tsr
        jmp txavail bit
        wait rise l0
        out l1 1
.wrap
"""

# An answer is three 12-bit words: ACK, data and parity. After a write's ACK the rest are 1s, which
# on an open-drain line is the same as letting go. Request bits 1 to 4 pick a record:
# {request byte, receiver setting for what follows, answer, handler}.
TARGET = """
CTRL  = 0x00
SHIFT = 0x05
FIFO  = 0x0D
RESET = 0x2D
TX    = 0x4C
        li   r7, idle
locked: waitev 0x02                 ; silent until a line reset
        in   r1, RESET
        in   r1, FIFO
        in   r1, FIFO
        in   r1, FIFO
        in   r1, FIFO
ready:  ld   r1, [r0+S8]
        out  r1, SHIFT
        ldi  r1, 3
        out  r1, CTRL
        jr   r7                     ; what is left to do after the last transfer
idle:   li   r3, RECORDS
        li   r7, idle
        waitev 0x01
        in   r1, FIFO
        mov  r2, r1
        andi r2, 0x1E
        shli r2, 1
        add  r2, r3
        ld   r6, [r2]
        sub  r6, r1
        bne  locked                 ; not a valid request
        ld   r5, [r2+2]
        ld   r6, [r5]
        out  r6, TX                 ; ACK: this one is urgent
        ld   r6, [r2+1]
        out  r6, SHIFT
        ld   r6, [r2+3]
        jr   r6
; ---- the target sends: ignore our own bits
h_apid: li   r7, p_apid
        b    h_read
h_ap:   li   r7, p_ap
h_read: ld   r6, [r5+1]
        out  r6, TX
        ld   r6, [r5+2]
        out  r6, TX
        waitev 0x01
        in   r1, FIFO
        ld   r1, [r0+S16]
        out  r1, SHIFT
        waitev 0x01
        in   r1, FIFO
        waitev 0x01
        in   r1, FIFO
        b    ready
; ---- the probe sends: r3 low half, r4 high half, r5 parity bit
h_ctrl: li   r7, p_ctrl
        b    h_write
h_sel:  li   r7, p_sel
h_write: ld  r6, [r0+S16]
        ld   r5, [r0+S1]
        waitev 0x01
        out  r6, SHIFT
        in   r1, FIFO
        waitev 0x01
        in   r3, FIFO
        waitev 0x01
        out  r5, SHIFT
        in   r4, FIFO
        waitev 0x01
        in   r5, FIFO
        b    ready
p_sel:  call parity                 ; SELECT: which AP bank
        sub  r2, r5
        bne  idle
        li   r1, h_ap
        mov  r2, r3
        andi r2, 0xF0
        cmpi r2, 0xF0
        bne  p1
        li   r1, h_apid
p1:     li   r2, AP_ID_RECORD
        st   r1, [r2+3]
        b    idle
p_ctrl: call parity                 ; CTRL/STAT: power-up requests are granted at once
        sub  r2, r5
        bne  idle
        li   r1, 0x0F00
        and  r3, r1
        li   r1, 0x5000
        and  r4, r1
        mov  r1, r4
        shli r1, 1
        or   r4, r1
        call parity
        ; three words from r4:r3 and the parity in r2
        li   r5, W_CTRL
        shli r2, 11
        mov  r1, r4
        shri r1, 5
        or   r2, r1
        st   r2, [r5+2]
        mov  r1, r4
        andi r1, 0x1F
        shli r1, 7
        mov  r2, r3
        shri r2, 9
        or   r1, r2
        st   r1, [r5+1]
        shli r3, 3
        ldi  r1, 1
        or   r3, r1
        st   r3, [r5]
        b    idle
p_ap:   li   r5, W_ZERO             ; an AP read's value is what the next read returns
        b    p2
p_apid: li   r5, W_APID
p2:     li   r4, W_RDBUFF
        ld   r1, [r5]
        st   r1, [r4]
        ld   r1, [r5+1]
        st   r1, [r4+1]
        ld   r1, [r5+2]
        st   r1, [r4+2]
        b    idle
; parity of r4:r3 in r2
parity: mov  r2, r3
        xor  r2, r4
        mov  r1, r2
        shri r1, 8
        xor  r2, r1
        mov  r1, r2
        shri r1, 4
        xor  r2, r1
        mov  r1, r2
        shri r1, 2
        xor  r2, r1
        mov  r1, r2
        shri r1, 1
        xor  r2, r1
        andi r2, 1
        ret
"""


def rx_shift(bits):
    return R.shift_cfg(rx_bits=bits, autopull=False)


def answer(data):
    b = swd.bits(swd.OK, 3) + swd.bits(data, 32) + [swd.parity(data)]
    return [swd.value(b[i:i + 12]) for i in (0, 12, 24)]


def target_image(dpidr, ap_idr):
    base = 4
    names = ("RECORDS", "AP_ID_RECORD", "W_CTRL", "W_ZERO", "W_APID", "W_RDBUFF")
    fixed = dict(S8=1, S16=2, S1=3)
    size = len(basm(TARGET, origin=base, consts={**fixed, **dict.fromkeys(names, 0)})[0])
    at = base + size
    where, data = {}, []

    def put(name, words):
        where[name] = at + len(data)
        data.extend(words)
    put("W_DPIDR", answer(dpidr))
    put("W_CTRL", answer(0))
    put("W_ZERO", answer(0))
    put("W_APID", answer(ap_idr))
    put("W_RDBUFF", answer(0))
    put("W_WRITE", [swd.OK | 0xFF8])
    where["RECORDS"] = at + len(data)
    where["AP_ID_RECORD"] = where["RECORDS"] + 4 * 0b1111
    code, labels = basm(TARGET, origin=base, consts={**fixed, **{n: where[n] for n in names}})
    assert len(code) == size
    for n in range(16):
        ap, rd, addr = n & 1, (n >> 1) & 1, (n >> 2) << 2
        if rd:
            source = "W_RDBUFF" if ap or addr == swd.DP_RDBUFF else \
                {swd.DP_DPIDR: "W_DPIDR", swd.DP_CTRL: "W_CTRL"}.get(addr, "W_ZERO")
            data += [swd.request(ap, rd, addr), rx_shift(6), where[source], labels["h_ap" if ap else "h_read"]]
        else:
            h = "h_write" if ap else {swd.DP_CTRL: "h_ctrl", swd.DP_SELECT: "h_sel"}.get(addr, "h_write")
            data += [swd.request(ap, rd, addr), rx_shift(5), where["W_WRITE"], labels[h]]
    return [0x8000 | (base - 1), rx_shift(8), rx_shift(16), rx_shift(1)] + code + data


async def start_target(dut, khz):
    h = await reset(dut)
    pins = OpenDrain(dut)
    lanes = dict(lanein0=R.lane_in(R.ui(SWCLK), R.uio(SWDIO)))
    await h.setup_engine(RX, assemble(TARGET_RX), div=1, shift=rx_shift(8), **lanes)
    await h.setup_engine(DETECT, assemble(TARGET_RESET), div=1, shift=R.shift_cfg(autopush=False), **lanes)
    await h.setup_engine(TX, assemble(TARGET_TX), div=1, shift=R.shift_cfg(tx_bits=12, autopush=False),
                         lanecfg=R.lane_cfg({1: {"od"}}), **lanes)
    await h.write(R.glob(R.G_PINSEL) + R.uio(SWDIO), R.pinsel(TX, 1))
    await h.write(R.SRAM_BASE, target_image(0x2BA01477, 0x24770011))
    await h.write(R.glob(R.G_CTRL), 0x107)
    await ClockCycles(dut.clk, 100)
    return ProbeModel(h, pins, khz)


TARGET_KHZ = 400


@cocotb.test()
async def test_swd_target(dut):
    """The chip plays a debug port: a probe connects, identifies it, powers it up, reads the AP's ID."""
    probe = await start_target(dut, TARGET_KHZ)
    line = await probe.clock(session())
    check_session(line)
    if sigrok.available():
        text = " | ".join(sigrok.swd_items(swd.waveform(line, 1e6 / TARGET_KHZ)))
        assert "IDCODE | OK | 0x2ba01477" in text, text


@cocotb.test()
async def test_swd_target_against_model(dut):
    """Random transfers with damage in some: the chip's line equals the model target's at every clock."""
    rng = random.Random(6)
    drive = swd.read(0, 0) + swd.connect() + swd.read(0, 0)    # the first read must get no answer
    for i in range(24):
        ap, addr = rng.getrandbits(1), 4 * rng.randrange(4)
        idle = rng.randrange(1, 4)
        if rng.random() < 0.5:
            part = swd.read(ap, addr, idle)
        else:
            data = rng.choice([0xF0, 0x50000000, 0x10000000, rng.getrandbits(32)])
            part = swd.write(ap, addr, data, idle)
            if rng.random() < 0.2:
                part[45] ^= 1                                  # bad parity: must be ignored
        drive += part
        if i % 8 == 7:                                         # a bad request locks it until a reset
            drive += swd.bits(swd.request(0, 1, 0) ^ 0x20, 8) + [None] * 5 + [0] * 3
            drive += swd.read(0, 0) + swd.line_reset()
    probe = await start_target(dut, TARGET_KHZ)
    line = await probe.clock(drive)
    want = swd.run(swd.Target(), drive)
    assert line == want, f"differs first at clock {next(i for i, (a, b) in enumerate(zip(line, want)) if a != b)}"


# ---------------------------------------------------------------------------------------------
# Act as the probe
# ---------------------------------------------------------------------------------------------

PROBE = """
        wait txavail
bit:    out l1 tsr side 0           ; SWCLK low
        nop
        in l1 side 1                ; SWCLK high; SWDIO is read as it was before the edge
        jmp txavail bit
        halt
"""
STREAM = """
STAT = 0x0B
        li   r4, DATA
        li   r5, RESULT
        ldi  r2, COUNT
        ldi  r3, COUNT
loop:   in   r1, STAT
        mov  r6, r1
        andi r1, 0x20
        beq  put
        in   r1, 0x0D
        st   r1, [r5]
        addi r5, r5, 1
        addi r3, r3, -1
        beq  done
put:    cmpi r2, 0
        beq  loop
        andi r6, 0x40
        bne  loop
        ld   r1, [r4]
        out  r1, 0x0C
        addi r4, r4, 1
        addi r2, r2, -1
        b    loop
done:   halt
"""


@cocotb.test()
@cocotb.parametrize(khz=[1000, 5000])
async def test_swd_probe(dut, khz):
    """The chip plays the probe against a target model. Letting go of the line is sending a 1."""
    h = await reset(dut)
    pins = OpenDrain(dut)
    await h.setup_engine(0, assemble(PROBE), div=15000 // khz, shift=R.shift_cfg(tx_bits=16, rx_bits=16),
                         lanecfg=R.lane_cfg({0: {"oe"}, 1: {"od"}}), lanein0=R.lane_in(0, R.uio(SWDIO)))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    await h.write(R.glob(R.G_PINSEL) + R.uio(SWDIO), R.pinsel(0, 1))
    drive = session()
    drive += [0] * (-len(drive) % 16)
    levels = [1 if d is None else d for d in drive]
    n = len(levels) // 16
    code, _ = basm(STREAM, consts=dict(DATA=64, RESULT=64 + n, COUNT=n))
    await h.write(R.SRAM_BASE, code)
    await h.write(R.SRAM_BASE + 64, [swd.value(levels[i:i + 16]) for i in range(0, len(levels), 16)])
    target = swd.Target()
    last = [1]

    async def step():
        held = target.step(pins.read(SWDIO))
        await until(now() + HOLD)
        pins.drive("target", SWDIO, held)

    def clock(uo):
        if uo & 1 and not last[0]:
            cocotb.start_soon(step())
        last[0] = uo & 1
        return last[0]
    Recorder(dut.uo_out, clock)
    await h.write(R.glob(R.G_CTRL), 0x101)
    await until(now() + len(levels) * 1e6 / khz + 5000)
    log = await h.read(R.SRAM_BASE + 64 + n, n)
    check_session([(w >> i) & 1 for w in log for i in range(16)])
    assert target.ctrl == 0xF0000000 and target.select == 0xF0
