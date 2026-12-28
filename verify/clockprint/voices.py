"""Who is speaking? Firmware that knows the nodes of a CAN bus by their clocks. For the chip as it is, two engines listen.

Every node counts out its bits with its own crystal, and no two crystals are alike. Between two falling edges of the same
frame lies a whole number of the sender's bits, so what is left over, measured with our clock, shows how much the two clocks
differ. One pair of edges is too short for that (one clock of ours in 100 bits is 80 millionths), so the byte-engine takes four
pairs in every frame and adds up the left-overs of every kind of frame until 16,384 bits have gone by. The sum, in our clocks,
is that sender's voice: one unit is half a millionth. A new sum that is far from what this kind of frame had before means that
somebody else sent it, and the byte-engine says so and names the kind of frame whose voice is nearest. Smaller differences
show in sixteen sums together.

Only edges between the arbitration field and the acknowledge count, because there one node alone drives the bus."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "sw"), os.path.join(HERE, "..", "..", "test")]

from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

BIT = 120                       # our clocks in a bit at 500 kbit/s
LOG, EDGE = 0, 1                # engines
WINDOW = 16384                  # bits in a sum
TABLE, ENTRY, KINDS = 384, 9, 14
TIMES = 336                     # the edges of this frame
MIDDLE = 2048                   # sums are kept this much higher, so that they stay positive
UNIT = 1e6 / WINDOW / BIT       # millionths per unit

# Pushes a word (its content means nothing) for every falling edge, three clocks after it
EDGES = """
.wrap_target
        wait fall l0
        push
.wrap
"""

# Logs the bits of a frame, 16 to a word; an interrupt after seven recessive bits. As in test/test_can.py.
BITS = """
        ld x 6
start:  wait fall l0 resync
.wrap_target
bit:    nop
        in l0
        jmp pin l0 one
        ld x 6
.wrap
one:    jmp x-- bit
        push block
        irq
        ld x 6
        jmp start
"""

# r3: time of the start of the frame; r7: where the next edge that counts goes; r4: kind of frame, 0 before.
# At the end of the frame up to four pairs of edges are compared: first with last, second with last but one, and so on.
# An entry of the table: kind, bits so far, sum of the left-overs, voice * 8, sums so far, last sum; then the same over sixteen
# sums: total so far, how many, total of the sixteen before.
VOICES = """
STAT = 0x0B
FIFO = 0x0D
FLAG = 0x0E
STAT1 = 0x2B
FIFO1 = 0x2D
TIMER = 0xB8
MAIL = 0xB0
idle:   li   r7, EDGE
        mov  r6, r7
        ldi  r4, 0
        waitev 2                    ; start of frame
        in   r3, TIMER
        in   r1, FIFO1
edge:   waitev 0x42                 ; an edge, or the frame is over
        in   r2, TIMER
        in   r1, STAT1
        andi r1, 0x20
        beq  over
        in   r1, FIFO1
        mov  r1, r7
        sub  r1, r6
        bne  keepit
        mov  r5, r2
        sub  r5, r3                 ; the arbitration must be over
        li   r1, AFTER
        sub  r5, r1
        bcs  log
keepit: st   r2, [r7]
        addi r7, r7, 1
log:    in   r1, STAT
        andi r1, 0x20
        beq  edge
        in   r1, FIFO
        cmpi r4, 0
        bne  edge
        mov  r4, r1                 ; the first 16 bits on the wire tell the kind
        b    edge

over:   in   r1, FIFO               ; what is left of the log
        in   r1, STAT
        andi r1, 0x20
        bne  over
        ldi  r1, 8
        out  r1, FLAG
        addi r7, r7, -2             ; the last edge is the acknowledge, from another node
        li   r3, TABLE
find:   ld   r1, [r3]
        beq  new
        sub  r1, r4
        beq  pair
        addi r3, r3, ENTRY
        li   r1, END
        sub  r1, r3
        bne  find
        b    idle                   ; more kinds than places: not watched
new:    st   r4, [r3]
        li   r1, MIDDLE
        st   r1, [r3+2]
pair:   ldi  r5, 60                 ; all distances together; 60 more to get the nearest whole bit
        mov  r2, r6
more:   mov  r1, r2
        sub  r1, r7
        bcc  summed                 ; the two have met
        li   r1, EDGE4
        sub  r1, r2
        beq  summed
        ld   r1, [r7]
        add  r5, r1
        ld   r1, [r2]
        sub  r5, r1
        addi r2, r2, 1
        addi r7, r7, -1
        b    more
summed: ldi  r6, 0
        li   r2, BIT256
divide: shli r6, 1
        sub  r5, r2
        bcs  less
        addi r6, r6, 1
        b    next
less:   add  r5, r2
next:   shri r2, 1
        cmpi r2, 60
        bne  divide
        sub  r5, r2                 ; r6 bits, r5 clocks left over
        ld   r2, [r3+2]
        add  r2, r5
        st   r2, [r3+2]
        ld   r1, [r3+1]
        add  r1, r6
        st   r1, [r3+1]
        li   r5, WINDOW
        sub  r1, r5
        bcs  back
        ld   r2, [r3+2]
        call judge
        ldi  r1, 0
        st   r1, [r3+1]
        li   r1, MIDDLE
        st   r1, [r3+2]
back:   b    idle

; r2: a finished sum of the entry at r3
judge:  st   r2, [r3+5]
        ld   r1, [r3+4]
        bne  heard
        mov  r5, r2                 ; the first one is taken as it is
        shli r5, 3
        st   r5, [r3+3]
        b    count
heard:  ld   r5, [r3+3]
        shri r5, 3
        sub  r2, r5                 ; how far from the voice we know
        cmpi r1, LEARN
        bcs  follow
        mov  r5, r2
        bpl  size
        ldi  r5, 0
        sub  r5, r2
size:   cmpi r5, LIMIT
        bcs  follow
        b    alarm
follow: ld   r5, [r3+3]             ; the voice follows by an eighth: crystals drift with the temperature
        add  r5, r2
        st   r5, [r3+3]
count:  ld   r1, [r3+4]
        cmpi r1, 255
        beq  full
        addi r1, r1, 1
        st   r1, [r3+4]
full:   cmpi r1, LEARN
        bcs  done
        ld   r1, [r3+6]             ; sixteen sums together hear four times as finely
        ld   r2, [r3+5]
        add  r1, r2
        st   r1, [r3+6]
        ld   r2, [r3+7]
        addi r2, r2, 1
        st   r2, [r3+7]
        cmpi r2, LONG
        bne  done
        ldi  r2, 0
        st   r2, [r3+6]
        st   r2, [r3+7]
        ld   r2, [r3+8]
        mov  r5, r1
        cmpi r2, 0
        beq  keep
        sub  r5, r2
        bpl  far
        mov  r5, r2
        sub  r5, r1
far:    li   r2, FINE
        sub  r5, r2
        bcs  keep
        shri r1, SHIFT              ; their mean is the better picture of the stranger
        st   r1, [r3+5]
        b    alarm
keep:   st   r1, [r3+8]
done:   ret

alarm:  out  r4, MAIL               ; which kind of frame
        ld   r2, [r3+5]
        out  r2, MAIL               ; the strange voice
        li   r5, 0x7FFF             ; whose is nearest?
        li   r4, TABLE
        ldi  r6, 0
other:  ld   r1, [r4+0]
        beq  told
        mov  r1, r4                 ; not its own: that one has begun to follow the stranger
        sub  r1, r3
        beq  on
        ld   r1, [r4+3]
        shri r1, 3
        sub  r1, r2
        bpl  plus
        ldi  r2, 0
        sub  r2, r1
        mov  r1, r2
        ld   r2, [r3+5]
plus:   sub  r1, r5
        bpl  no
        add  r1, r5
        mov  r5, r1
        ld   r6, [r4+0]
no:
on:     addi r4, r4, ENTRY
        li   r1, END
        sub  r1, r4
        bne  other
told:   out  r6, MAIL
        out  r5, MAIL               ; and how far away
        ret
"""


LIMIT, FINE, LEARN, LONG = 90, 480, 4, 16                # see study.py


def image(limit=LIMIT, fine=FINE, learn=LEARN, long=LONG):
    code, _ = basm(VOICES, consts=dict(AFTER=round(15.5 * BIT), BIT256=BIT * 256, WINDOW=WINDOW, EDGE=TIMES,
                                       EDGE4=TIMES + 4, TABLE=TABLE, ENTRY=ENTRY, END=TABLE + ENTRY * KINDS,
                                       MIDDLE=MIDDLE, LIMIT=limit, FINE=fine, LONG=long, SHIFT=long.bit_length() - 1, LEARN=learn))
    assert len(code) <= TIMES, len(code)
    return code


def setup(board, **options):
    """Loads and starts the chip; the bus comes in on ui[0]."""
    listen = round(256 * BIT * 0.967 / 4)
    board.setup_engine(LOG, assemble(BITS), div=listen >> 8, frac=listen & 255, shift=R.shift_cfg(rx_bits=16, rx_lsb=False, autopull=False),
                       code=R.code_cfg(dpll=True), lanein0=R.lane_in(R.ui(0)))
    board.setup_engine(EDGE, assemble(EDGES), div=1, frac=0, shift=R.shift_cfg(rx_bits=16, autopull=False, autopush=False), code=0,
                       lanein0=R.lane_in(R.ui(0)))
    code = image(**options)
    board.write(R.SRAM_BASE, code)
    board.write(R.SRAM_BASE + TABLE, [0] * (ENTRY * KINDS))
    board.write(R.glob(R.G_CTRL), [0x100 | 1 << LOG | 1 << EDGE])


def table(board):
    """{kind: (bits so far, sum, voice in units, sums so far, last sum, sums in the long one, the long one before)}"""
    w = board.read(R.SRAM_BASE + TABLE, ENTRY * KINDS)
    rows = [w[i:i + ENTRY] for i in range(0, len(w), ENTRY)]
    return {r[0]: (r[1], r[2] - MIDDLE, r[3] / 8 - MIDDLE, r[4], r[5] - MIDDLE, r[7], r[8]) for r in rows if r[0]}


def alarms(board):
    """[(kind, strange voice, kind whose voice is nearest, distance)] waiting in the mailbox"""
    out = []
    while (board.read(R.glob(R.MBOX_STAT)) >> 3 & 7) >= 4:
        kind, voice, who, far = (board.read(R.glob(R.MBOX)) for _ in range(4))
        out.append((kind, voice - MIDDLE, who, far))
    return out
