"""LoRa without a radio.

An output pin that is switched on the edges of a 60 MHz clock repeats its spectrum every 60 MHz. If it swings at f0 = 3.9 MHz, there is a weak
copy at 15 x 60 + 3.9 = 903.9 MHz. Move f0 up and down the way LoRa does, by 125 kHz in a millisecond, and the copy is a LoRa message.

One bit-engine switches the pin in two instructions. Its divider counts in 1/256 of a clock. The byte-engine works the chirps out while they are
sent: about every 3 us it sets the divider to where the chirp is then; what is lost in rounding goes into the next value. Before that it makes the message: whitening, checksum, header, Hamming code, interleaving and Gray code. Nothing comes
from a table of samples, and three bit-engines stay free.

The copy is stronger the further the pin's own frequency is from a multiple of 60 MHz: at 914.9 MHz 11 dB stronger than at 903.9, by calculation. It
needs edges on whole clocks: on half clocks the spectrum repeats every 120 MHz, and nothing much is left there. Leave DIV_FRAC bit 8 off.

Simulation only. The pin also sends at its own frequency and at many others where that is not allowed: on a table only through a cable and an
attenuator, or with a filter.

Host: the number of bytes into the mailbox, then the bytes, two to a word."""

import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

CLOCK, WIDTH = 60e6, 125e3
SWEEP = 61440                                                   # a chirp in the byte-engine's units: clocks at SF7, 2, 4 ... clocks above
BITS = "set l0=1\nset l0=0\n"
VARS = "LIM FC NEXT OFF LEN CUR TAIL KK CL NP OP END IX".split()
PIECES = 15                                                     # of a chirp, each with its own correction
LONGEST = 54                                                    # bytes in a message
FAST = not os.environ.get("RADIO_SLOW")                         # the byte-engine fetches ahead and sets the divider about every microsecond
STEP, NEAR = (int(x) for x in os.environ.get("RADIO_STEP", "70,260" if FAST else "200,520").split(","))         # clocks at SF7

FIRMWARE = """
        jal  r7, main
        .space
; the Hamming code of the 16 half bytes, last bit first
TAB:    .word TABLE
; which bits of length and flags go into each of the header's five check bits
MASKS:  .word 0xF00
        .word 0x8E1
        .word 0x49A
        .word 0x257
        .word 0x12F

main:   call get
        st   r1, [r0+LEN]
        shli r1, 4
        ldi  r2, 3                      ; code 4/5, with a checksum
        or   r1, r2
        li   r6, NIB
        mov  r2, r1
        shri r2, 8
        st   r2, [r6]
        mov  r2, r1
        shri r2, 4
        andi r2, 15
        st   r2, [r6+1]
        ldi  r2, 3
        st   r2, [r6+2]
        ldi  r4, 0
        ldi  r5, MASKS
head:   ld   r2, [r5]
        and  r2, r1
        call par
        shli r4, 1
        or   r4, r2
        addi r5, r5, 1
        cmpi r5, MASKS+5
        bne  head
        mov  r2, r4
        shri r2, 4
        st   r2, [r6+3]
        andi r4, 15
        st   r4, [r6+4]
        addi r6, r6, 5
; the bytes: whitened, low half first; the checksum is of all but the last two, which are added to it
        out  r0, CRCVAL
        ldi  r5, 255
        ldi  r3, 0
byte:   mov  r1, r3
        andi r1, 1
        bne  low
        call get
        st   r1, [r0+CUR]
        shri r1, 8
        b    has
low:    ld   r1, [r0+CUR]
has:    andi r1, 255
        ld   r2, [r0+LEN]
        sub  r2, r3
        cmpi r2, 3
        bcs  tail
        out  r1, FEED
        b    white
tail:   ld   r2, [r0+TAIL]
        shli r2, 8
        or   r2, r1
        st   r2, [r0+TAIL]
white:  xor  r1, r5
        mov  r2, r1
        andi r2, 15
        st   r2, [r6]
        shri r1, 4
        andi r1, 15
        st   r1, [r6+1]
        addi r6, r6, 2
        mov  r1, r5
        shri r1, 3
        mov  r2, r1
        shri r2, 1
        xor  r1, r2
        shri r2, 1
        xor  r1, r2
        shri r2, 2
        xor  r1, r2
        andi r1, 1
        shli r5, 1
        or   r5, r1
        addi r3, r3, 1
        ld   r1, [r0+LEN]
        sub  r1, r3
        bne  byte
        in   r1, CRCVAL
        ld   r2, [r0+TAIL]
        xor  r1, r2
        ldi  r2, 4
crc:    mov  r4, r1
        andi r4, 15
        st   r4, [r6]
        addi r6, r6, 1
        shri r1, 4
        addi r2, r2, -1
        bne  crc
        st   r6, [r0+END]
        ldi  r2, 12
fill:   st   r0, [r6]
        addi r6, r6, 1
        addi r2, r2, -1
        bne  fill

; blocks of KK half bytes become CL symbols each
        li   r1, NIB
        st   r1, [r0+NP]
        li   r1, SYM
        st   r1, [r0+OP]
        ldi  r1, SF-2
        ldi  r2, 8
block:  st   r1, [r0+KK]
        st   r2, [r0+CL]
        addi r1, r1, -1
        st   r1, [r0+IX]
        ld   r3, [r0+NP]
        addi r4, r1, 1
code:   ld   r1, [r3]
        ldi  r2, TAB
        add  r1, r2
        ld   r1, [r1]
        ld   r2, [r0+CL]
        cmpi r2, 8
        beq  full
        mov  r2, r1                     ; code 4/5: only the parity of all four
        shri r2, 1
        andi r2, 8
        xor  r1, r2
full:   st   r1, [r3]
        addi r3, r3, 1
        addi r4, r4, -1
        bne  code
row:    ld   r3, [r0+IX]                ; the first bit of the rows, one row further back for every bit
        ld   r5, [r0+KK]
        ldi  r4, 0
bit:    ld   r6, [r0+NP]
        add  r6, r3
        ld   r1, [r6]
        mov  r2, r1
        shli r2, 1
        st   r2, [r6]
        shri r1, 7
        andi r1, 1
        shli r4, 1
        or   r4, r1
        addi r3, r3, -1
        bpl  back
        ld   r3, [r0+KK]
        addi r3, r3, -1
back:   addi r5, r5, -1
        bne  bit
        ld   r3, [r0+IX]                ; next time one further on
        addi r3, r3, 1
        ld   r1, [r0+KK]
        mov  r2, r3
        sub  r2, r1
        bne  keep
        ldi  r3, 0
keep:   st   r3, [r0+IX]
        cmpi r1, SF
        beq  gray
        mov  r2, r4                     ; two bits less: a parity bit and a nought
        call par
        shli r4, 1
        or   r4, r2
        shli r4, 1
gray:   mov  r2, r4
        shri r2, 1
        xor  r4, r2
        mov  r2, r4
        shri r2, 2
        xor  r4, r2
        mov  r2, r4
        shri r2, 4
        xor  r4, r2
        mov  r2, r4
        shri r2, 8
        xor  r4, r2
        addi r4, r4, 1
        shli r4, 16-SF
        shri r4, 16-SF
        mov  r2, r4                     ; as a place in the chirp: 15/16 of the full scale
        shli r4, 16-SF
        shli r2, 12-SF
        sub  r4, r2
        ld   r6, [r0+OP]
        st   r4, [r6]
        addi r6, r6, 1
        st   r6, [r0+OP]
        ld   r1, [r0+CL]
        addi r1, r1, -1
        st   r1, [r0+CL]
        bne  row
        ld   r1, [r0+NP]
        ld   r2, [r0+KK]
        add  r1, r2
        st   r1, [r0+NP]
        ld   r2, [r0+END]
        sub  r1, r2
        ldi  r1, KSF
        ldi  r2, 5
        bcs  block
        li   r1, 0xFFFF
        st   r1, [r6]

; send. Each time round the value for a moment to come is worked out, and set when that moment is there. r2 that moment, r3 the place in the
; chirp then, r7 all ones if it goes up, r5 what rounding has left. A jump in the chirp gets a moment of its own: 1 us late is an eighth of a turn
        li   r1, LIST
        st   r1, [r0+NEXT]
        ldi  r1, 8
        out  r1, LANECFG
        ldi  r1, 3
        out  r1, CTRL
        ldi  r5, 0
        in   r2, TIMER
        b    next
now:    ld   r1, [r0+LIM]
        sub  r1, r3
        li   r4, NEAR
        sub  r1, r4
        bcs  jump
        ldi  r1, STEP
        add  r3, r1
        shli r1, SF-7
        add  r2, r1
value:
SLOPE
        xor  r4, r7
        mov  r1, r3                     ; the pin's frequency is not quite straight if the divider is
        shri r1, 12
        ld   r1, [r1+BEND]
        add  r4, r1
        ld   r1, [r0+FC]
        add  r4, r1
        add  r4, r5
        mov  r5, r4
        andi r5, 255
        shri r4, 8
wait:   in   r1, TIMER
        sub  r1, r2
        bmi  wait
        out  r4, FRAC
        b    now
jump:   add  r1, r4
        shli r1, SF-7
        add  r2, r1
        ldi  r3, 0
        ld   r1, [r0+LIM]
        ld   r4, [r0+OFF]
        st   r4, [r0+LIM]               ; from the top to the bottom, and on to where it began
        shri r1, 12
        cmpi r1, 15
        bne  next
        ld   r1, [r0+OFF]
        cmpi r1, 0
        bne  value
next:   ld   r4, [r0+NEXT]
        ld   r1, [r4]
        addi r4, r4, 1
        st   r4, [r0+NEXT]
        mov  r4, r1
        shri r4, 12
        cmpi r4, 15
        beq  other
        st   r1, [r0+OFF]
        mov  r3, r1
        li   r7, 0xFFFF
        li   r1, UP
        st   r1, [r0+FC]
whole:  li   r1, 0xF000
limit:  st   r1, [r0+LIM]
        b    value
other:  ldi  r7, 0
        st   r0, [r0+OFF]
        li   r4, DOWN
        st   r4, [r0+FC]
        andi r1, 255
        cmpi r1, 1
        beq  whole
        cmpi r1, 2
        li   r1, 0x3C00
        beq  limit
        out  r0, CTRL                   ; the end
        out  r0, LANECFG
        jal  r7, main

par:    mov  r3, r2
        shri r3, 8
        xor  r2, r3
        mov  r3, r2
        shri r3, 4
        xor  r2, r3
        mov  r3, r2
        shri r3, 2
        xor  r2, r3
        mov  r3, r2
        shri r3, 1
        xor  r2, r3
        andi r2, 1
        ret
get:    in   r1, BOXES
        andi r1, 7
        beq  get
        in   r1, BOX
        ret
; the symbols, and 8 further on the half bytes they are made of: a symbol never overwrites one that is still needed
LIST:   .word LISTED
SYM:    .word 0
"""


def hamming(x):
    d = [x >> 3 & 1, x >> 2 & 1, x >> 1 & 1, x & 1]
    bits = d[::-1] + [d[3] ^ d[2] ^ d[1], d[2] ^ d[1] ^ d[0], d[3] ^ d[2] ^ d[0], d[3] ^ d[1] ^ d[0]]
    return sum(b << 7 - i for i, b in enumerate(bits))


def slope(f0):
    """(whole clocks of the divider, shifts whose sum is the slope: 1/256 of its steps per unit of the chirp, UP, DOWN, corrections, slope's error)"""
    n = 256 * PIECES
    d = [CLOCK / 2 / (f0 + WIDTH * ((i + 0.5) / n - 0.5)) for i in range(n)]
    whole = int(d[-1])
    assert int(d[0]) == whole, "a whole clock lies within the sweep, take another frequency"
    want = CLOCK / 2 * (1 / (f0 - WIDTH / 2) - 1 / (f0 + WIDTH / 2)) * 65536 / SWEEP

    def value(t):
        return sum((1 if k > 0 else -1) * 2.0 ** -abs(k) for k in t)
    terms = min((t for n in (1, 2, 3, 4) for t in itertools.combinations([s * k for k in range(1, 15) for s in (1, -1)], n) if t[0] > 0),
                key=lambda t: (max(0.0005, abs(value(t) / want - 1)), len(t)))
    middle, across = CLOCK / 2 / f0 - whole, want * SWEEP / 65536                       # and the rest, the same for up and down
    rest = [(d[i] + d[n - 1 - i]) / 2 - whole - middle for i in range(n)]
    bend = [round(sum(rest[256 * i:256 * i + 256]) / 256 * 65536) for i in range(PIECES)]
    lost = sum(0.5 if k > 0 else -0.5 for k in terms)            # each shift drops half a unit on average, and "all ones" is one less than minus
    up, down = (middle + across / 2) * 65536 - lost + 1, (middle - across / 2) * 65536 + lost
    return whole, terms, round(up), round(down), bend, value(terms) / want - 1


def image(f0, sf=7, sync=0x34, preamble=8, change=()):
    """(SRAM, the bit-engine's store, whole clocks of the divider, words used)"""
    whole, terms, up, down, bend, _ = slope(f0)
    lines = ["        mov  r4, r3", f"        shri r4, {terms[0]}"]
    for k in terms[1:]:
        lines += ["        mov  r1, r3", f"        shri r1, {abs(k)}", f"        {'add' if k > 0 else 'sub'}  r4, r1"]
    unit = SWEEP >> sf
    listed = [0] * preamble + [(sync >> 4 << 3) * unit, ((sync & 15) << 3) * unit, 0xF001, 0xF001, 0xF002]
    text = FIRMWARE.replace("SLOPE\n", "\n".join(lines) + "\n").replace("LISTED", "\n        .word ".join(map(str, listed)))
    text = text.replace(".word TABLE", "\n        ".join(f".word {hamming(x)}" for x in range(16)))
    for old, new in change:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    for old, new in {"16-SF": 16 - sf, "12-SF": 12 - sf, "SF-7": sf - 7, "SF-2": sf - 2, "KSF": sf - 2 * (sf > 10), "MASKS+5": 1 + len(VARS) + PIECES + 21}.items():
        text = text.replace(old, str(new))
    names = {n: 1 + i for i, n in enumerate(VARS)}
    consts = dict(names, BEND=1 + len(VARS), SF=sf, STEP=-(-STEP >> sf - 7), NEAR=-(-NEAR >> sf - 7), UP=up & 0xFFFF, DOWN=down, TIMER=0xB8, BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, CRCVAL=0x95,
                  FEED=0x97, FRAC=R.E_DIV_FRAC, LANECFG=R.E_LANECFG, CTRL=R.E_CTRL)
    text = text.replace(".space", ".word 0\n" * len(VARS) + "".join(f".word {b}\n" for b in bend))
    labels = basm(text, origin=0, consts=dict(consts, NIB=0))[1]
    code = basm(text, origin=0, consts=dict(consts, NIB=labels["SYM"] + 8))[0]
    assert labels["SYM"] + 8 + 9 + 2 * LONGEST + 12 <= 512
    return code, assemble(BITS), whole, labels


if __name__ == "__main__":
    for f0 in (3.9e6, 4.1e6, 7.9e6, 8.1e6, 13.92e6):
        print(f0, slope(f0), len(image(f0)[0]), "words and the message")
