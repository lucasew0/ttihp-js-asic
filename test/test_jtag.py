# SPDX-License-Identifier: Apache-2.0
"""JTAG on BRAAVOS: listen to a session, act as a chip with a test access port, act as the probe.

Listening and as a target: ui[0] TCK, ui[1] TMS, ui[2] TDI, and TDO on ui[3] (listening) or uo[0]
(target). As the probe: uo[1] TCK, uo[2] TMS, uo[3] TDI and ui[3] TDO."""

import random

import cocotb
from cocotb.triggers import ClockCycles

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from protocols import jtag, sigrok
from wire import Recorder, now, play, until

TCK, TMS, TDI, TDO = range(4)         # ui pins
IDCODE = 0x1C401A5B                   # version 1, part 0xC401, a made-up maker

# Reads the pins at each rising edge of TCK
LISTEN = """
.wrap_target
        wait rise l0
        in l1
        in l2
        in l3
.wrap
"""
LOGGER = """
        li   r4, LOG
loop:   waitev 0x01
        in   r1, 0x0D
        st   r1, [r4]
        addi r4, r4, 1
        b    loop
"""


def session():
    s = jtag.reset() + jtag.scan("DR", jtag.bits(0, 32)) + jtag.scan("IR", jtag.bits(0xA, 4))
    s += jtag.scan("DR", jtag.bits(0xBEEF, 16)) + jtag.scan("DR", jtag.bits(0x1234, 16), pause_after=5)
    return s + jtag.scan("IR", jtag.bits(0xF, 4)) + jtag.scan("DR", jtag.bits(0b1011001, 7))


def answers(steps):
    """What the target model says to a list of (tms, tdi)."""
    tap = jtag.Tap(IDCODE, user=0x5AA5)
    return [(tms, tdi, tap.step(tms, tdi)) for tms, tdi in steps]


@cocotb.test()
@cocotb.parametrize(tck_mhz=[1, 5])
async def test_jtag_listen(dut, tck_mhz):
    """The chip logs TMS, TDI and TDO at every clock; the log gives back every scan."""
    h = await reset(dut)
    await h.setup_engine(0, assemble(LISTEN), div=1, shift=R.shift_cfg(rx_bits=15, autopull=False),
                         lanein0=R.lane_in(R.ui(TCK), R.ui(TMS)), lanein1=R.lane_in(R.ui(TDI), R.ui(TDO)))
    code, _ = basm(LOGGER, consts={"LOG": 32})
    await h.write(R.SRAM_BASE, code)
    await h.write(R.glob(R.G_CTRL), 0x101)
    steps = answers(session() + [(0, 1)] * 5)                  # clocks in IDLE fill the last word
    n = len(steps) // 5

    def pins(v):
        for pin, level in enumerate(v):
            h.set_input(pin, level)
    await play(jtag.waveform(steps, 1000 / tck_mhz, start_ns=now() + 500), pins)
    await ClockCycles(dut.clk, 100)
    log = await h.read(R.SRAM_BASE + 32, n)
    got = [tuple((w >> (3 * i + k)) & 1 for k in range(3)) for w in log for i in range(5)]
    assert got == steps[:5 * n]
    scans = jtag.decode(got)
    assert [(s.kind, jtag.value(s.tdo)) for s in scans] == \
        [("DR", IDCODE), ("IR", 1), ("DR", 0x5AA5), ("DR", 0xBEEF), ("IR", 1), ("DR", 0b0110010)]


# ---------------------------------------------------------------------------------------------
# Act as a target
# ---------------------------------------------------------------------------------------------

TAP_IN = """
.wrap_target
        wait rise l0
        in l1
        in l2
.wrap
"""
TAP_OUT = """
.wrap_target
        wait txavail
        wait low l0
        out l1 tsr
.wrap
"""

# The state machine is a table: for each state {what to do at a rising edge, next state for TMS = 0,
# next for TMS = 1, what to do on arrival}. Loading an instruction rewrites the CAPTURE-DR and
# SHIFT-DR entries. r1, r2 = data register, r3 = state, r4 = instruction register
TAP = """
RX   = 0x0D
TX   = 0x2C
MBOX = 0xB0
        li   r3, S_RESET
        b    a_reset
loop:   waitev 0x01
        in   r5, RX                 ; TMS, TDI
        ld   r6, [r3]
        jr   r6
; ---- at a rising edge, in the state before it
e_capid: ld  r1, [r0+ID_LO]
        ld   r2, [r0+ID_HI]
        b    next
e_capuser: ld r1, [r0+USER]
        b    next
e_capbyp: ldi r1, 0
        b    next
e_sh32: shri r1, 1
        mov  r6, r2
        shli r6, 15
        or   r1, r6
        shri r2, 1
        mov  r6, r5
        shri r6, 1
        shli r6, 15
        or   r2, r6
        b    next
e_sh16: shri r1, 1
        mov  r6, r5
        shri r6, 1
        shli r6, 15
        or   r1, r6
        b    next
e_sh1:  mov  r1, r5
        shri r1, 1
        b    next
e_capir: ldi r4, 1
        b    next
e_shir: shri r4, 1
        mov  r6, r5
        shri r6, 1
        shli r6, 3
        or   r4, r6
next:   andi r5, 1
        add  r3, r5
        ld   r3, [r3+1]
        ld   r6, [r3+3]
        jr   r6
; ---- on arrival
a_shdr: out  r1, TX
        b    loop
a_shir: out  r4, TX
        b    loop
a_exit: ldi  r6, 1                  ; TDO is silent outside SHIFT; an open-drain pin lets go
        out  r6, TX
        b    loop
a_updr: ld   r6, [r0+ISUSER]
        beq  loop
        st   r1, [r0+USER]
        out  r1, MBOX
        b    loop
a_reset: ldi r4, IR_ID
a_upir: li   r5, S_CAPDR
        ldi  r6, 0
        st   r6, [r0+ISUSER]
        cmpi r4, IR_ID
        beq  u_id
        cmpi r4, IR_USER
        beq  u_user
        li   r6, e_capbyp
        st   r6, [r5]
        li   r6, e_sh1
        b    u_end
u_id:   li   r6, e_capid
        st   r6, [r5]
        li   r6, e_sh32
        b    u_end
u_user: li   r6, 1
        st   r6, [r0+ISUSER]
        li   r6, e_capuser
        st   r6, [r5]
        li   r6, e_sh16
u_end:  li   r5, S_SHDR
        st   r6, [r5]
        b    loop
"""


def tap_image(idcode, user):
    base = 6
    fixed = dict(ID_LO=1, ID_HI=2, USER=3, ISUSER=4, IR_ID=0xE, IR_USER=0xA)
    size = len(basm(TAP, origin=base, consts={**fixed, "S_RESET": 0, "S_CAPDR": 0, "S_SHDR": 0})[0])
    table = base + size
    at = {s: table + 4 * i for i, s in enumerate(jtag.STATES)}
    code, labels = basm(TAP, origin=base, consts={**fixed, "S_RESET": at["RESET"], "S_CAPDR": at["CAPTURE-DR"],
                                                  "S_SHDR": at["SHIFT-DR"]})
    edge = {"CAPTURE-IR": "e_capir", "SHIFT-IR": "e_shir", "CAPTURE-DR": "e_capid", "SHIFT-DR": "e_sh32"}
    arrive = {"SHIFT-DR": "a_shdr", "SHIFT-IR": "a_shir", "UPDATE-DR": "a_updr", "UPDATE-IR": "a_upir",
              "RESET": "a_reset", "EXIT1-DR": "a_exit", "EXIT1-IR": "a_exit"}
    rows = []
    for s in jtag.STATES:
        n0, n1 = jtag.NEXT[s]
        rows += [labels[edge.get(s, "next")], at[n0], at[n1], labels[arrive.get(s, "loop")]]
    return [0x8000 | (base - 1), idcode & 0xFFFF, idcode >> 16, user, 0, 0] + code + rows


async def start_tap(dut):
    h = await reset(dut)
    await h.setup_engine(0, assemble(TAP_IN), div=1, shift=R.shift_cfg(rx_bits=2, autopull=False),
                         lanein0=R.lane_in(R.ui(TCK), R.ui(TMS)), lanein1=R.lane_in(R.ui(TDI)))
    await h.setup_engine(1, assemble(TAP_OUT), div=1, shift=R.shift_cfg(tx_bits=1, autopush=False),
                         lanecfg=R.lane_cfg({1: {"oe"}}), lanein0=R.lane_in(R.ui(TCK)))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(1, 1))
    await h.write(R.SRAM_BASE, tap_image(IDCODE, 0x5AA5))
    await h.write(R.glob(R.G_CTRL), 0x103)
    await ClockCycles(dut.clk, 500)
    return h


async def probe(dut, h, steps, tck_khz):
    """Clock (tms, tdi) steps into the chip as a probe does; returns them with TDO read at each rise."""
    half, out = 5e5 / tck_khz, []
    for tms, tdi in steps:
        h.set_input(TCK, 0)
        h.set_input(TMS, tms)
        h.set_input(TDI, tdi)
        await until(now() + half)
        out.append((tms, tdi, int(dut.uo_out.value) & 1))
        h.set_input(TCK, 1)
        await until(now() + half)
    h.set_input(TCK, 0)
    return out


def scans_of(steps):
    return [(s.kind, s.tdi, s.tdo) for s in jtag.decode(steps)]


TAP_KHZ = 200


@cocotb.test()
async def test_jtag_target(dut):
    """The chip plays a target: ID code after reset, a register that can be written and read, bypass."""
    h = await start_tap(dut)
    got = await probe(dut, h, session(), TAP_KHZ)
    assert scans_of(got) == scans_of(answers(session()))
    assert [await h.read(R.glob(R.MBOX)) for _ in range(2)] == [0xBEEF, 0x1234]
    if sigrok.available():
        seen = sigrok.jtag_scans(jtag.waveform(got, 1e6 / TAP_KHZ))
        assert ("DR", "TDO", IDCODE, 32) in seen, seen


@cocotb.test()
async def test_jtag_target_random_walk(dut):
    """300 random clocks through all 16 states, then a reset: the chip and the model agree everywhere."""
    h = await start_tap(dut)
    rng = random.Random(5)
    steps, state, seen = jtag.reset(), "IDLE", set()
    for _ in range(300):
        # Resets are easy to reach by chance and hide the rest, so leave SELECT-IR mostly downwards
        tms = int(rng.random() < (0.1 if state == "SELECT-IR" else 0.45))
        state = jtag.NEXT[state][tms]
        seen.add(state)
        steps.append((tms, rng.getrandbits(1)))
    assert len(seen) > 8              # a random walk need not see every state
    steps += jtag.reset() + jtag.scan("DR", jtag.bits(0x0F0F0F0F, 32))
    got = scans_of(await probe(dut, h, steps, TAP_KHZ))
    want = scans_of(answers(steps))
    assert len(want) > 10 and got == want


# ---------------------------------------------------------------------------------------------
# Act as the probe
# ---------------------------------------------------------------------------------------------

# Two bits per clock from the FIFO: TMS, TDI. Four ticks per clock.
PROBE = """
        wait txavail
bit:    out l1 tsr side 0           ; TCK low
        out l2 tsr
        in l3 side 1                ; TCK high; TDO is read as it was before the edge
        jmp txavail bit
        set l0=0
        halt
"""
# Streams COUNT words from SRAM to the engine and stores as many words of TDO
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
@cocotb.parametrize(tck_mhz=[1, 3])
async def test_jtag_probe(dut, tck_mhz):
    """The chip plays the probe against a target model: reads its ID, writes and reads a register."""
    h = await reset(dut)
    await h.setup_engine(0, assemble(PROBE), div=15 // tck_mhz, shift=R.shift_cfg(tx_bits=16, rx_bits=8),
                         lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}, 2: {"oe"}}), lanein1=R.lane_in(0, R.ui(TDO)))
    await h.write(R.eng(0, R.E_PC), 0b0110)                    # TCK idles low
    for pin in (0, 1, 2):
        await h.write(R.glob(R.G_PINSEL) + R.uo(pin + 1), R.pinsel(0, pin))
    steps = session()
    steps += [(0, 1)] * (-len(steps) % 8)
    n = len(steps) // 8
    words = [sum((tms | (tdi << 1)) << (2 * i) for i, (tms, tdi) in enumerate(steps[k:k + 8]))
             for k in range(0, len(steps), 8)]
    code, _ = basm(STREAM, consts=dict(DATA=64, RESULT=64 + n, COUNT=n))
    await h.write(R.SRAM_BASE, code)
    await h.write(R.SRAM_BASE + 64, words)

    # The target: a model that sees only the wires. TDO moves 20 ns after TCK falls.
    tap, seen = jtag.Tap(IDCODE, user=0x5AA5), []
    last = [0]

    def target(uo):
        tck, tms, tdi = (uo >> 1) & 1, (uo >> 2) & 1, (uo >> 3) & 1
        if tck and not last[0]:
            seen.append((tms, tdi, tap.step(tms, tdi)))
        elif last[0] and not tck:
            cocotb.start_soon(late(tap.tdo))
        last[0] = tck
        return tck, tms, tdi

    async def late(level):
        await until(now() + 20)
        h.set_input(TDO, level)
    rec = Recorder(dut.uo_out, target)
    await h.write(R.glob(R.G_CTRL), 0x101)
    await until(now() + len(steps) * 1000 / tck_mhz + 5000)
    assert [(a, b) for a, b, _ in seen] == steps
    result = await h.read(R.SRAM_BASE + 64 + n, n)
    got = [(tms, tdi, (result[i // 8] >> (i % 8)) & 1) for i, (tms, tdi) in enumerate(steps)]
    assert scans_of(got) == scans_of(answers(steps))
    # TMS and TDI must be steady for 20 ns on both sides of each rising edge of TCK
    rises = [t for (_, a), (t, b) in zip(rec.wave, rec.wave[1:]) if b[0] and not a[0]]
    moves = [t for (_, a), (t, b) in zip(rec.wave, rec.wave[1:]) if a[1:] != b[1:]]
    assert min(abs(m - r) for m in moves for r in rises) >= 20
