"""The chip finds every thermometer on one wire by itself, measures with all of them and writes the degrees as text. No computer.

Work is shared. Engine 0 makes the slots, each in steps of a microsecond: it pulls the wire for 3 us, sends one bit (a 1 lets go),
looks 13 us after the beginning and rests. A slot for reading is the same as one that sends a 1, so one program does both. Engine 1
is the serial line for the text. The byte-engine does the thinking: the search of the 1-Wire bus (two bits back from all sensors at
once, one bit out: who doesn't agree leaves), checksums, sign and decimals.

    28-0000055ABCDE +23.4375        the number as Linux writes it
    28-0000066789AB ?               gone, or its checksum was wrong three times
    nobody                          no sensor, or the wire is held down"""

import bisect
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board, R  # isort: skip     (also finds the firmware that belongs to the chip)
from braavos import byteasm
from braavos.bitasm import assemble as basm
from design import CHIP, TOP

WIRE, TEXT, MOST = 0, 1, 8                                      # uio0, uio1, sensors in the list

SLOTS = """
.wrap_target
next:   pull block              ; one bit
        jmp doorbell reset      ; or a reset, if the bell has rung
        set l0=0 [2]            ; 3 us low
        out l0 tsr [7]          ; the bit: a 1 lets go
        nop [1]
        in l0                   ; 13 us after the beginning
        ld x 50
hold:   jmp x-- hold
        set l0=1 [5]            ; 65 us; then at least 5 us of rest
.wrap
reset:  set l0=0
        ld y 7
down:   ld x 62
d:      jmp x-- d
        jmp y-- down            ; 521 us
        set l0=1
        ld x 64
there:  jmp x-- there
        in l0                   ; 67 us after letting go: 0 if somebody is there
        ld y 6
quiet:  ld x 62
q:      jmp x-- q
        jmp y-- quiet           ; the sensors have 480 us
        in l0                   ; 0: somebody holds the wire down
        jmp next
"""

LINE = """
        pull block
        set l0=0 [7]
        ld x 7
bit:    out l0 tsr [6]
        jmp x-- bit
        set l0=1 [7]
"""

PROGRAM = """
        b start
B1:     .word 0                 ; ways back. An address in brackets reaches word 31 at most
B2:     .word 0
B3:     .word 0
LAST:   .word 0                 ; search: the bit where it turned to 0 although there was a 1 as well
ZERO:   .word 0
DIR:    .word 0
MASK:   .word 0
WORD:   .word 0
FOUND:  .word 0                 ; sensors in the list
WHO:    .word 0
TRIES:  .word 0
LOW:    .word 0
HIGH:   .word 0
SUM:    .word 0
ID:     .word 0                 ; the number the search works on
        .word 0
        .word 0
        .word 0

start:  ldi r1, 0
        st r1, [r0+FOUND]
        st r1, [r0+LAST]
        ldi r1, 3
        st r1, [r0+TRIES]
find:   call reset              ; ---- the search, once for every sensor
        bne lost
        ldi r3, 0xF0
        call send
        ldi r1, 0
        st r1, [r0+ZERO]
        ldi r4, 1               ; the bit, from 1
        ldi r3, ID
        st r3, [r0+WORD]
        ldi r6, 1
        ldi r5, 0
fbit:   ldi r1, 1
        call slot
        st r1, [r0+DIR]
        ldi r1, 1
        call slot
        ld r2, [r0+DIR]
        mov r3, r1
        and r3, r2
        bne wrong               ; nobody answers any more
        xor r1, r2
        bne go                  ; all the same: r2
        ld r1, [r0+LAST]
        mov r2, r4
        sub r2, r1
        beq one                 ; here it was 0 last time
        bcc zero                ; behind it: 0 first
        ld r2, [r0+WORD]        ; before it: as last time
        ld r2, [r2]
        and r2, r6
        bne one
zero:   st r4, [r0+ZERO]
        ldi r2, 0
        b go
one:    ldi r2, 1
go:     ld r3, [r0+WORD]
        ld r1, [r3]
        or r1, r6
        cmpi r2, 0
        bne put
        xor r1, r6
put:    st r1, [r3]
        mov r1, r2
        call crc
        mov r1, r2
        call slot
        shli r6, 1
        bne same
        ldi r6, 1
        ld r3, [r0+WORD]
        addi r3, r3, 1
        st r3, [r0+WORD]
same:   addi r4, r4, 1
        cmpi r4, 65
        bne fbit
        cmpi r5, 0
        bne wrong
        ld r3, [r0+FOUND]       ; into the list
        mov r2, r3
        shli r2, 2
        li r1, LIST
        add r2, r1
        ld r1, [r0+ID]
        st r1, [r2]
        ld r1, [r0+ID1]
        st r1, [r2+1]
        ld r1, [r0+ID2]
        st r1, [r2+2]
        ld r1, [r0+ID3]
        st r1, [r2+3]
        addi r3, r3, 1
        st r3, [r0+FOUND]
        cmpi r3, MOST
        beq all
        ld r1, [r0+ZERO]
        st r1, [r0+LAST]
        cmpi r1, 0
        bne find
        b all
wrong:  ld r1, [r0+TRIES]       ; nobody answered, or the checksum is wrong: once more
        addi r1, r1, -1
        st r1, [r0+TRIES]
        bne find
lost:   jal r0, none
all:    call reset              ; ---- all measure at the same time
        ldi r3, 0xCC
        call send
        ldi r3, 0x44
        call send
        li r4, WAIT
busy:   ldi r1, 1
        call slot
        bne done                ; the wire is high: the last one has finished
        addi r4, r4, -1
        bne busy
done:   ldi r1, 0
        st r1, [r0+WHO]
read:   ldi r1, 3               ; ---- one after the other
        st r1, [r0+TRIES]
again:  call reset
        bne bad
        ldi r3, 0x55
        call send
        ldi r6, 0
addr:   call place
        ld r3, [r1]
        call send
        call place
        ld r3, [r1]
        shri r3, 8
        call send
        addi r6, r6, 1
        cmpi r6, 4
        bne addr
        ldi r3, 0xBE
        call send
        ldi r5, 0
        call recv
        st r3, [r0+LOW]
        call recv
        st r3, [r0+HIGH]
        ldi r1, 0
        st r1, [r0+SUM]
        ldi r6, 7
rest:   call recv
        ld r1, [r0+SUM]
        or r1, r3
        st r1, [r0+SUM]
        addi r6, r6, -1
        bne rest
        ld r1, [r0+SUM]         ; nothing but zeros has a right checksum: then the wire is held down
        beq bad
        cmpi r5, 0
        beq good
bad:    ld r1, [r0+TRIES]
        addi r1, r1, -1
        st r1, [r0+TRIES]
        bne again
good:   call name
        ld r1, [r0+TRIES]
        cmpi r1, 0
        bne degrees
        ldi r1, 63
        call put1
        b eol
degrees: ld r3, [r0+HIGH]
        shli r3, 8
        ld r1, [r0+LOW]
        or r3, r1
        ldi r1, 43
        cmpi r3, 0
        bpl plus
        xor r1, r1
        sub r1, r3
        mov r3, r1
        ldi r1, 45
plus:   call put1
        mov r4, r3              ; sixteenths
        shri r3, 4
        ldi r5, 0               ; has there been a digit
        ldi r6, 100
        call digit
        ldi r6, 10
        call digit
        ldi r5, 1
        ldi r6, 1
        call digit
        ldi r1, 46
        call put1
        andi r4, 15             ; times 625
        ldi r5, 1
        mov r3, r4
        shli r3, 9
        mov r1, r4
        shli r1, 7
        sub r3, r4
        add r3, r1              ; 640 - 1, less 14
        mov r1, r4
        shli r1, 4
        sub r3, r1
        add r3, r4
        add r3, r4
        li r6, 1000
        call digit
        ldi r6, 100
        call digit
        ldi r6, 10
        call digit
        ldi r6, 1
        call digit
eol:    call crlf
        ld r1, [r0+WHO]
        addi r1, r1, 1
        st r1, [r0+WHO]
        ld r2, [r0+FOUND]
        sub r1, r2
        bne read
        jal r0, start
none:   ld r1, [r0+FOUND]       ; a search that broke off: go on with those already found
        cmpi r1, 0
        beq empty
        jal r0, all
empty:  li r6, NOBODY
let:    ld r1, [r6]
        beq said
        call put1
        addi r6, r6, 1
        b let
said:   call crlf
        ldi r6, 50
pause:  call reset
        addi r6, r6, -1
        bne pause
        jal r0, start

reset:  st r7, [r0+B1]          ; ---- r1 and the flags: 0 if somebody is there
        li r1, 0x100
        out r1, BELL
        call slot
        st r1, [r0+DIR]
        li r1, 0x200
        out r1, BELL
        call answer
        ldi r2, 1
        xor r1, r2              ; the wire has to be up again at the end
        ld r2, [r0+DIR]
        or r1, r2
        ld r7, [r0+B1]
        cmpi r1, 0
        ret
slot:   out r1, SEND0           ; ---- sends r1, gives back in r1 and the flags what the wire said
answer: in r1, STAT0
        andi r1, 0x20
        beq answer
        in r1, GOT0
        andi r1, 1
        ret
send:   st r7, [r0+B1]          ; ---- the lower byte of r3. Keeps r5, r6
        ldi r4, 8
sbit:   mov r1, r3
        andi r1, 1
        call slot
        shri r3, 1
        addi r4, r4, -1
        bne sbit
        ld r7, [r0+B1]
        ret
recv:   st r7, [r0+B1]          ; ---- a byte into r3, the checksum goes on in r5
        ldi r4, 8
        ldi r3, 0
rbit:   ldi r1, 1
        call slot
        shri r3, 1
        cmpi r1, 0
        beq low
        ldi r2, 0x80
        or r3, r2
low:    st r7, [r0+B2]
        call crc
        addi r4, r4, -1
        bne rbit
        ld r7, [r0+B1]
        ret
crc:    xor r1, r5              ; ---- bit r1 into r5. Keeps r2 to r4, r6
        shri r5, 1
        andi r1, 1
        beq even
        ldi r1, 0x8C
        xor r5, r1
even:   ret
place:  ld r1, [r0+WHO]         ; ---- where word r6 of this sensor's number is
        shli r1, 2
        add r1, r6
        li r2, LIST
        add r1, r2
        ret
name:   st r7, [r0+B3]          ; ---- 28-0000055ABCDE and a blank
        ldi r6, 0
        call place
        ld r3, [r1]
        call hex2
        ldi r1, 45
        call put1
        ldi r6, 3
        call place
        ld r3, [r1]
        call hex2
        ldi r6, 2
words:  call place
        ld r3, [r1]
        shri r3, 8
        call hex2
        call place
        ld r3, [r1]
        call hex2
        addi r6, r6, -1
        bne words
        call place
        ld r3, [r1]
        shri r3, 8
        call hex2
        ldi r1, 32
        call put1
        ld r7, [r0+B3]
        ret
hex2:   st r7, [r0+B2]
        mov r1, r3
        shri r1, 4
        call hex
        mov r1, r3
        call hex
        ld r7, [r0+B2]
        ret
hex:    andi r1, 15
        cmpi r1, 10
        bcs small
        addi r1, r1, 7
small:  ldi r2, 48
        add r1, r2
put1:   in r2, STAT1            ; ---- a character
        andi r2, 0x40
        bne put1
        out r1, SEND1
        ret
crlf:   st r7, [r0+B2]
        ldi r1, 13
        call put1
        ldi r1, 10
        call put1
        ld r7, [r0+B2]
        ret
digit:  st r7, [r0+B2]          ; ---- how often r6 goes into r3; no zeros in front while r5 is 0
        ldi r1, 48
more:   mov r2, r3
        sub r2, r6
        bcs out
        mov r3, r2
        addi r1, r1, 1
        b more
out:    cmpi r1, 48
        bne yes
        cmpi r5, 0
        beq skip
yes:    ldi r5, 1
        call put1
skip:   ld r7, [r0+B2]
        ret
NOBODY: .word 110
        .word 111
        .word 98
        .word 111
        .word 100
        .word 121
        .word 0
LIST:
"""

NUMBERS = {"MOST": MOST, "WAIT": 12500, "BELL": R.E_FLAGS, "SEND0": R.E_TXFIFO, "STAT0": R.E_STATUS, "GOT0": R.E_RXFIFO, "SEND1": 0x20 + R.E_TXFIFO,
           "STAT1": 0x20 + R.E_STATUS}


def firmware(text=PROGRAM, **change):
    consts = {**NUMBERS, **change}
    words, labels = byteasm.assemble(text, consts={**consts, "ID1": 0, "ID2": 0, "ID3": 0})
    consts.update(ID1=labels["ID"] + 1, ID2=labels["ID"] + 2, ID3=labels["ID"] + 3)
    words, labels = byteasm.assemble(text, consts=consts)
    assert len(words) + 4 * consts["MOST"] <= 512, len(words)
    return words, labels


def start(baud=115200, slots=SLOTS, text=PROGRAM, clocks_per_us=60, **change):
    """A board with the chip, its programs loaded and running. The host has nothing more to do."""
    b = Board(CHIP, TOP, ena=1, uio_in=0xFF)
    b.setup_engine(0, basm(slots), div=clocks_per_us, shift=R.shift_cfg(1, 1, True, True, False, True), lanecfg=R.lane_cfg({0: {"od", "oe"}}), lanein0=R.lane_in(WIRE))
    div = round(60e6 / baud / 8 * 256)
    b.setup_engine(1, basm(LINE), div=div >> 8, frac=div & 255, shift=R.shift_cfg(8, 8, True, True, False, False), lanecfg=R.lane_cfg({0: {"oe"}}))
    for e, pin in ((0, WIRE), (1, TEXT)):
        b.write(R.eng(e, R.E_PC), [1])                          # both lines at rest before they reach the pins
        b.write(R.glob(R.G_PINSEL) + pin, [R.pinsel(e, 0)])
    words, b.at = firmware(text, **change)
    b.write(0, words)
    b.write(R.glob(R.G_CTRL), [0x103])
    return b


class Reader:
    """A serial line of its own: the text at uio`TEXT`."""

    def __init__(s, b, baud=115200):
        s.b, s.bit, s.edges = b, 60e6 / baud, [(0, 1)]
        b.every_clock.append(s.look)

    def look(s, sim=None):
        v = s.b.sim.uio_out >> TEXT & 1
        if v != s.edges[-1][1]:
            s.edges.append((s.b.n, v))

    def text(s):
        e, out, i, t = s.edges, "", 0, 0
        at = [x[0] for x in e]
        level = lambda t: e[bisect.bisect_right(at, t) - 1][1]
        while i < len(e):
            if e[i][1] or e[i][0] < t:
                i += 1
                continue
            t0 = e[i][0]
            if t0 + 9.5 * s.bit > s.b.n:
                break
            v = [level(t0 + (k + 0.5) * s.bit) for k in range(10)]
            out += chr(sum(b << k for k, b in enumerate(v[1:9]))) if not v[0] and v[9] else "#"
            t = t0 + 9.5 * s.bit
        return out


def expected(sensor):
    """The line for a sensor, written a second time from the data sheet"""
    d, r = sensor.degrees, sensor.rom
    return f"{r[0]:02X}-{int.from_bytes(bytes(r[1:7]), 'little'):012X} {'-' if d < 0 else '+'}{abs(d) / 16:.4f}"
