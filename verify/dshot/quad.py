"""The chip flies a quadcopter's four motors: four bit-engines send four DShot frames on the same clock and read four answers on
the same four wires (bidirectional DShot, 150 to 1200 kbit/s), the byte-engine makes the frames, decodes the answers and goes round.

A bit's width needs no branch: a bit is eight ticks, three at the active level, three that show the bit itself, two at rest.
The wire of bidirectional DShot is turned over: it rests high, a pulse is low, and the checksum is turned over as well.
The ESC answers 30 us later on the same wire with the time of an electrical turn, 21 bits at 5/4 of the speed, each
1 of the code a change of the level. Engine and byte-engine share the work: the line decoder turns changes into bits (upside
down: it gives 1 for no change), every change sets the sampling clock right, the byte-engine looks the five-bit codes up."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board                                     # noqa: E402  (also finds the firmware that belongs to the chip)
from design import CHIP, TOP                                   # noqa: E402

from braavos import byteasm                                    # noqa: E402
from braavos import regs as R                                  # noqa: E402
from braavos.bitasm import assemble as basm                    # noqa: E402

BITS = """
        pull block              ; 16 bits, upside down
bit:    out l0 0 [2]            ; 3 ticks active
        out l0 tsr [2]          ; 3 ticks: a 1, which is sent as 0, stays active
        out l0 1                ; 2 ticks at rest, with the jump
        jmp !txempty bit
        halt
hear:   wait fall l0 resync [1] ; the answer's first bit says nothing: skip it
""" + "        in l0 dec\n" * 20 + "        halt\n"

CODES = [0x19, 0x1B, 0x12, 0x13, 0x1D, 0x15, 0x16, 0x17, 0x1A, 0x09, 0x0A, 0x0B, 0x1E, 0x0D, 0x0E, 0x0F]      # of the sixteen nibbles
SENDER, LISTENER = 0, R.code_cfg(rx="nrzi", dpll=True)        # CODE: its own edges must not set the sender's clock right
SHARE = 0.775                                                   # of a frame's bit: a bit of the answer, between 3/4 and 4/5
TURNED = 0xFFF0
LOST, BROKEN = 0xFFFF, 0xFFFE                                   # instead of an answer: none came, or one with a mistake in it



def firmware(bit, both_ways=True, gap=1800, rounds=7500):
    """`bit`: clocks a bit of the frame. `gap`: clocks until the ESC's answer begins, at least. `rounds`: clocks from frame to frame."""
    tick, sample = bit * 256 // 8, round(bit * 256 * SHARE)     # a bit of the answer: 4/5 of a frame's by the book, 3/4 of it with some ESCs
    port = lambda e, off: 0x20 * e + off
    table = [next((n for n, c in enumerate(CODES) if c == x ^ 31), 0x100) for x in range(32)]
    lines = ["        b go            ; stands for code 0, which doesn't exist", *(f"        .word {x}" for x in table[1:])]
    lines += ["GAS:", *["        .word 0"] * 4, "SAYS:", *[f"        .word {LOST}"] * 4, "ROUNDS: .word 0", "RAW:", *["        .word 0"] * 12, "go:     li r6, GAS"]
    talk = [(R.E_DIV_INT, tick >> 8), (R.E_DIV_FRAC, tick & 255), (R.E_LANECFG, R.lane_cfg({0: {"oe"} if both_ways else {"oe", "inv_out"}})), (R.E_START, 0), (R.E_CODE, SENDER)]
    hear = [(R.E_LANECFG, 0), (R.E_DIV_INT, sample >> 8), (R.E_DIV_FRAC, sample & 255), (R.E_START, basm(BITS).labels["hear"]), (R.E_CODE, LISTENER)]

    def setup(what):
        return [x for off, v in what for x in [f"        {'ldi' if v < 256 else 'li'} r1, {v}"] + [f"        out r1, {port(e, off)}" for e in range(4)]]

    def until(name, clocks):
        return [f"        li r2, {clocks}", f"{name}:     in r1, 0xB8", "        sub r1, r2", f"        bcs {name}"]

    start = ["        ldi r1, 15", f"        out r1, {R.G_CTRL}"]
    lines += setup(talk)
    for e in range(4):                                          # the frame: 12 bits and the checksum
        lines += [f"        ld r1, [r6+{e}]", "        mov r2, r1", "        shri r2, 4", "        xor r2, r1", "        mov r3, r1", "        shri r3, 8", "        xor r2, r3",
                  "        andi r2, 15", "        shli r1, 4", "        or r1, r2"]
        lines += [f"        li r2, {TURNED if both_ways else 0xFFFF}", "        xor r1, r2"]      # the program sends a 1 as 0; both ways the sum is turned over once more
        lines += [f"        out r1, {port(e, R.E_TXFIFO)}"]
    lines += until("w3", rounds - 20) + start + ["        out r0, 0xB8"]                          # the timer counts from the frame's beginning
    if both_ways:                                               # while it goes out: the answers of the last round
        for e in range(4):
            lines += [f"        ld r1, [r6+{9 + 3 * e}]", f"        ld r3, [r6+{10 + 3 * e}]", f"        ld r2, [r6+{11 + 3 * e}]", "        cmpi r1, 2", "        call decode", f"        st r4, [r6+{4 + e}]"]
        lines += until("w1", 16 * bit + 40) + setup(hear) + start + until("w2", 16 * bit + gap + 600 + 21 * bit * 4 // 5)
        for e in range(4):                                      # a whole answer is two words of ten bits
            lines += [f"        in r1, {port(e, R.E_STATUS)}", "        shri r1, 11", "        andi r1, 7", f"        st r1, [r6+{9 + 3 * e}]"]
            lines += [x for k in (1, 2) for x in (f"        in r1, {port(e, R.E_RXFIFO)}", f"        st r1, [r6+{9 + 3 * e + k}]")]
    lines += ["        ld r1, [r6+8]", "        addi r1, r1, 1", "        st r1, [r6+8]", "        jal r0, go"]
    ten = ["        mov r1, r3", "        shri r1, 5", "        ld r1, [r1+0]", "        or r5, r1", "        shli r4, 4", "        xor r4, r1",
           "        andi r3, 31", "        ld r1, [r3+0]", "        or r5, r1", "        shli r4, 4", "        xor r4, r1"]
    lines += ["decode: ldi r4, 0", "        bne none", "        ldi r5, 0", *ten, "        mov r3, r2", *ten]       # LOST if there weren't two words
    lines += ["        mov r1, r4", "        shri r1, 8", "        xor r1, r4", "        mov r2, r1", "        shri r2, 4", "        xor r1, r2", "        andi r1, 15", "        cmpi r1, 15",
              "        bne bad", "        shri r5, 4", "        bne bad", "        shri r4, 4", "        ret", "none:   addi r4, r0, -1", "        ret", "bad:    addi r4, r0, -2", "        ret"]
    return byteasm.assemble("\n".join(lines))


class Quad:
    """The chip on a bench with four ESCs at uio0 to uio3. An ESC: f(time in clocks, level it sees) -> the level it drives, or None."""

    def __init__(s, bit, escs, both_ways=True, first=(0, 0, 0, 0), **k):
        s.b = b = Board(CHIP, TOP, ena=1, uio_in=0xFF if both_ways else 0xF0)
        s.escs, s.fights, s.seen = escs, 0, [[] for _ in range(4)]
        for e in range(4):
            b.setup_engine(e, basm(BITS), div=8, shift=R.shift_cfg(16, 10, False, False, True, True), sscfg=R.SS_DPLL_HALF, lanein0=R.lane_in(e))
            b.write(R.glob(R.G_PINSEL) + e, [R.pinsel(e, 0)])
        words, s.at = firmware(bit, both_ways, **k)
        b.write(0, words)
        s.rest = 1 if both_ways else 0
        s.wire = [s.rest] * 4
        s.gas(first)
        b.every_clock.append(s.clock)
        b.write(R.glob(R.G_CTRL), [0x100])

    def gas(s, four):
        """four throttles, or pairs (throttle, telemetry bit)"""
        s.b.write(s.at["GAS"], [v[0] << 1 | v[1] if isinstance(v, tuple) else v << 1 for v in four])

    def says(s):
        return [int(v) for v in s.b.read(s.at["SAYS"], 4)]

    def clock(s, sim):
        w = 0
        for e in range(4):
            chip = sim.uio_out >> e & 1 if sim.uio_oe >> e & 1 else None
            esc = s.escs[e](s.b.n, s.wire[e])
            if chip is not None and esc is not None:
                s.fights += 1
            v = chip if chip is not None else esc if esc is not None else s.rest     # a resistor holds the wire at rest
            if v != s.wire[e]:
                s.seen[e].append((s.b.n, v))
            s.wire[e] = v
            w |= v << e
        sim.uio_in = 0xF0 | w
