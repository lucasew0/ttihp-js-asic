"""A box between a lighting program and its lamps: the computer sends Enttec's messages over a serial line, the chip drives the DMX512 line.

The messages are those of the "DMX USB Pro" interface, which most lighting programs know: 7E, label, length (low byte first), data, E7. The chip knows

    label 6     send these 25 to 513 bytes (start code, then up to 512 channels) over and over
    label 3     say the break, the mark after it and the rate         -> 7E 03 05 00 | version | 17 | 4 | 40 | E7      (units of 10.67 us, frames a second)
    label 10    say the serial number                                 -> 7E 0A 04 00 | four bytes, packed decimal, low byte first | E7

and skips every other one. Shorter universes are sent too: the chip then lengthens the mark so that two breaks are never closer than 1204 us, which ANSI E1.11
asks for. A frame is a break of 176 us (the usual value, 92 is the least), a mark of 44 us, then the slots without a pause, 44 us each: 43.9 frames a second.

Engine 0 reads the serial line, engine 2 sends the answers. Engine 1 sends words of eleven levels, 4 us each; it looks whether there is a word before it
begins, so a late byte-engine makes a mark longer and never bends a slot. A break is four words of low.

All 512 channels are in the memory once, so a message that comes in during a frame is seen in that frame from some channel on: each channel has its old or
its new value and nothing else, but the two halves of a 16-bit channel may be one frame apart. What can't be seen from the messages: a byte changed on the
serial line (the format has no check).

Left out: label 4 (change break and rate), 5, 8 and 9 (receive DMX), RDM. The chip gives 3.3 V on one pin, a real line wants an RS-485 driver."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board, R  # isort: skip     (also finds the firmware that belongs to the chip)
from braavos import byteasm
from braavos.bitasm import assemble as basm
from design import CHIP, TOP

SERIAL, WIRE, ANSWER = 0, 0, 1                                  # ui0, uio0, uio1
SERIAL_NUMBER = 20270102
PARAMETERS = bytes([0x44, 1, 17, 4, 40])                       # version 1.44, break, mark, rate
BUF = 512 - 257                                                 # 513 bytes, two in a word, the first one low

READ = """
.wrap_target
        wait fall l0 resync     ; two ticks a bit from here on
        ld x 7
        nop
b:      in l0
        jmp x-- b
.wrap
"""
SLOTS = """
        set l0=1
.wrap_target
        wait txavail
        ld x 9
b:      out l0 tsr [3]          ; five ticks a bit
        jmp x-- b
        out l0 tsr [3]
.wrap
"""
BYTES = """
        set l0=1
.wrap_target
        wait txavail            ; four ticks a bit
        ld x 8
b:      out l0 tsr [2]
        jmp x-- b
        out l0 tsr [2]
.wrap
"""
PROGRAM = """
        b start
LABEL:  .word 0
NEW:    .word 0                 ; slots in the universe that is sent from the next break on
LEN:    .word 0                 ; slots in the frame on the wire
WANT:   .word 0                 ; answers still to give: 1 parameters, 2 serial number
MARK:   .word 0x7ff
STOPS:  .word 0x600
MAX:    .word 513
MOST:   .word 600
SAVE:   .word 0
AT:     .word 0
ABUF:   .word BUF
PARAMS:
{params}
SERNO:
{serno}

start:  ld r1, [r0+MARK]        ; the line rests high
        out r1, {slots}
        ldi r4, 0               ; r4: what comes next in the frame: 0 to 3 break, 4 mark, from 5 on slots
        ldi r6, 0               ; r6: next byte of an answer, 0 none
        ldi r5, first           ; r5: what the next byte is
loop:   in r1, {status}
        andi r1, 32
        beq idle
        in r1, {byte}
        jr r5

idle:   in r1, {full}           ; the DMX line first
        andi r1, 64
        bne reply
        cmpi r4, 0
        bne going
        ld r1, [r0+NEW]
        beq reply
        st r1, [r0+LEN]
going:  cmpi r4, 4
        bcs low
        beq mark
        mov r1, r4
        addi r1, r1, -5
        ld r7, [r0+LEN]
        sub r7, r1
        beq short
        bcs short
        mov r7, r1
        shri r7, 1
        ld r1, [r0+ABUF]
        add r7, r1
        ld r7, [r7]
        mov r1, r4
        andi r1, 1
        bne even                ; slot 0 is step 5
        shri r7, 8
even:   andi r7, 255
        shli r7, 1
        ld r1, [r0+STOPS]
        or r1, r7
        b send
short:  cmpi r4, 28             ; 28 words of 44 us: at least 1204 us from break to break
        bcs mark
        ldi r4, 0
        b loop
low:    ldi r1, 0
        b send
mark:   ld r1, [r0+MARK]
send:   out r1, {slots}
        addi r4, r4, 1
jloop:  b loop

reply:  cmpi r6, 0
        bne more
        ld r1, [r0+WANT]
        beq loop
        mov r7, r1
        andi r7, 1
        beq number
        addi r1, r1, -1
        ldi r6, PARAMS
        b wanted
number: ldi r1, 0
        ldi r6, SERNO
wanted: st r1, [r0+WANT]
        b loop
more:   in r1, {afull}
        andi r1, 64
        bne jloop
        ld r1, [r6]
        addi r6, r6, 1
        mov r7, r1
        cmpi r7, 0xe7           ; no answer holds it but at its end
        bne sendb
        ldi r6, 0
sendb:  shli r1, 1
        ld r7, [r0+STOPS]
        or r1, r7
        out r1, {answer}
        b jloop

first:  cmpi r1, 0x7e
        bne jloop
        ldi r5, label
        b jloop
label:  st r1, [r0+LABEL]
        ldi r5, lenlow
        b jloop
lenlow: mov r3, r1              ; r3: bytes still to come
        ldi r5, lenhi
        b jloop
lenhi:  shli r1, 8
        or r3, r1
        ldi r5, first
        ld r7, [r0+MOST]
        sub r7, r3
        bcs jloop               ; over 600: no message
        ldi r5, last
        ldi r2, 0               ; r2: bytes that came
        cmpi r3, 0
        beq jloop
        ldi r5, data
        ld r7, [r0+MAX]
        sub r7, r3
        bcs skip
        b jloop
skip:   st r0, [r0+LABEL]       ; more than a universe: pass over it
jl2:    b jloop
data:   ld r7, [r0+LABEL]
        cmpi r7, 6
        bne next
        st r6, [r0+SAVE]
        mov r6, r2
        shri r6, 1
        ld r7, [r0+ABUF]
        add r6, r7
        ld r7, [r6]             ; the other half stays as it is
        st r6, [r0+AT]
        mov r6, r2
        andi r6, 1
        beq lowhalf
        andi r7, 255
        shli r1, 8
        b join
lowhalf: shri r7, 8
        shli r7, 8
join:   or r1, r7
        ld r6, [r0+AT]
        st r1, [r6]
        ld r6, [r0+SAVE]
next:   addi r2, r2, 1
        addi r3, r3, -1
        bne jl2
        ldi r5, last
        b jl2
last:   ldi r5, first
        cmpi r1, 0xe7
        bne jl2
        ld r1, [r0+LABEL]
        cmpi r1, 6
        beq take
        cmpi r1, 3
        beq params
        cmpi r1, 10
        bne jl2
        ldi r1, 2
        b want
params: ldi r1, 1
want:   ld r7, [r0+WANT]
        or r7, r1
        st r7, [r0+WANT]
        b jl2
take:   st r2, [r0+NEW]
        b jl2
"""


def image(text=PROGRAM, number=SERIAL_NUMBER):
    serno = message(10, bytes.fromhex(f"{number:08d}")[::-1])
    consts = {k: "\n".join(f".word {v}" for v in m) for k, m in (("params", message(3, PARAMETERS)), ("serno", serno))}
    consts |= {"status": R.E_STATUS, "byte": R.E_RXFIFO}
    consts |= {"slots": R.eng(1, R.E_TXFIFO) & 255, "full": R.eng(1, R.E_STATUS) & 255, "answer": R.eng(2, R.E_TXFIFO) & 255, "afull": R.eng(2, R.E_STATUS) & 255}
    words, _ = byteasm.assemble(f"BUF = {BUF}\n" + text.format(**consts))
    assert len(words) <= BUF, len(words)
    return words


class Console:
    """The chip between a computer's serial line and the lamps. `wire` and `answer` are [(ns, level, None while nobody drives it)]."""

    def __init__(s, baud=250_000, text=PROGRAM, slots=SLOTS, div=48, frac=0, read=READ):
        s.b = b = Board(CHIP, TOP, uio_in=0, ena=1)
        b.ui = 1 << SERIAL
        half, quarter = round(60e6 * 256 / (2 * baud)), round(60e6 * 256 / (4 * baud))
        b.setup_engine(0, basm(read), div=half >> 8, frac=half & 255, shift=R.shift_cfg(0, 8, False, True, False, True), lanein0=R.lane_in(R.ui(SERIAL)))
        b.setup_engine(1, basm(slots), div=div, frac=frac, shift=R.shift_cfg(11, 0, True, False, True, False), lanecfg=R.lane_cfg({0: {"oe"}}))
        b.setup_engine(2, basm(BYTES), div=quarter >> 8, frac=quarter & 255, shift=R.shift_cfg(10, 0, True, False, True, False), lanecfg=R.lane_cfg({0: {"oe"}}))
        b.write(0, image(text))
        for e in (1, 2):
            b.write(R.eng(e, R.E_PC), [0])
        b.write(R.glob(R.G_CTRL), [0x107])
        b.write(R.glob(R.G_PINSEL) + WIRE, [R.pinsel(1, 0)])     # the wires rest high before the pins see them
        b.write(R.glob(R.G_PINSEL) + ANSWER, [R.pinsel(2, 0)])
        s.wire, s.answer = [], []
        s.look()

    def look(s):
        for pin, log in ((WIRE, s.wire), (ANSWER, s.answer)):
            v = s.b.sim.uio_out >> pin & 1 if s.b.sim.uio_oe >> pin & 1 else None
            if not log or v != log[-1][1]:
                log.append((s.b.ns, v))

    def run(s, line, until):
        """line: [(ns from now, level)]"""
        b, sim, t0 = s.b, s.b.sim, s.b.n
        todo = [(t0 + round(t * .06), v) for t, v in line]
        end, k = t0 + round(until * .06), 0
        while b.n < end:
            while k < len(todo) and todo[k][0] <= b.n:
                b.host.set_input(SERIAL, todo[k][1])
                k += 1
            sim.ui_in = b.spi | b.ui
            b.n += sim.quiet(max(1, (min(end, todo[k][0]) if k < len(todo) else end) - b.n))
            s.look()
        return s


def message(label, data=b""):
    return bytes([0x7E, label, len(data) & 255, len(data) >> 8]) + bytes(data) + b"\xe7"


def serial(data, baud, start=0, pause=lambda: 0):
    """-> [(ns, level)], ns at the end"""
    line, level, t = [], 1, start
    for byte in data:
        for k, v in enumerate([0] + [byte >> i & 1 for i in range(8)] + [1]):
            if v != level:
                line.append((t + k * 1e9 / baud, v))
                level = v
        t += 10e9 / baud + pause()
    return line, t
