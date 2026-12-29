"""The chip finds out by itself where the middle is.

What HEAR sees of the other end is only a third of the supply, around the middle. No data sheet says exactly where an input changes its mind. Two more pins with
resistors (3.3k and 10k) at HEAR, each high, low or let go, move the level in nine steps. Both ends send a slow square wave at the same time; each tries all steps, notes
at which of them it sees the other one go up and down, takes the middle of those and goes on sending for a while, so that the other one finds its step too."""

import both as B  # isort: skip  (first: it sets the paths)
from both import R, assemble
from braavos.byteasm import assemble as basm

STEPS = 9
FIRMWARE = """
        jal  r7, main
FIRST:  .word 0
LAST:   .word 0
PREV:   .word 99
GOOD:   .word 0xFFFF
LEFT:   .word 6
TABLE:  .space
main:   ldi  r6, 0
scan:   ldi  r4, 0
        li   r1, 0xFFFF
        st   r1, [r0+FIRST]
step:   ld   r1, [r4+TABLE]
        out  r1, PULL3
        shri r1, 12
        out  r1, LEVELS3
        ldi  r3, 9                      ; five words for what is still in the queue, four to look at
        ldi  r2, 0
word:   in   r1, STATUS3
        andi r1, 0x20
        beq  word
        in   r5, RX3
        addi r6, r6, 1                  ; our own wave for the other end
        ldi  r1, 13
        mov  r7, r6
        andi r7, 2
        beq  wave
        ldi  r1, 14
wave:   out  r1, LEVELS1
        cmpi r3, 5
        bcc  skip
        ldi  r1, 1
        cmpi r5, 0
        beq  low
        or   r2, r1                     ; there was a 1
low:    addi r5, r5, 1
        beq  skip
        ldi  r1, 2
        or   r2, r1                     ; there was a 0
skip:   addi r3, r3, -1
        bne  word
        cmpi r2, 3
        bne  next
        st   r4, [r0+LAST]
        ld   r1, [r0+FIRST]
        bpl  next
        st   r4, [r0+FIRST]
next:   addi r4, r4, 1
        cmpi r4, STEPS
        bne  step
        ld   r1, [r0+GOOD]
        bpl  more
        ld   r1, [r0+FIRST]
        bmi  scan
        ld   r2, [r0+LAST]
        sub  r2, r1                     ; one or two steps can be our own wave, which is not taken away quite
        cmpi r2, 2
        bcs  scan
        ld   r2, [r0+LAST]
        add  r1, r2
        ld   r2, [r0+PREV]
        st   r1, [r0+PREV]
        sub  r2, r1
        addi r2, r2, 1
        cmpi r2, 3
        bcc  scan                       ; the same twice in a row, or half a step beside it
        shri r1, 1
        st   r1, [r0+GOOD]
        b    scan
more:   ld   r1, [r0+LEFT]
        addi r1, r1, -1
        st   r1, [r0+LEFT]
        bne  scan
        ld   r4, [r0+GOOD]
        ld   r1, [r4+TABLE]
        out  r1, PULL3
        shri r1, 12
        out  r1, LEVELS3
        ldi  r1, REST
        out  r1, LEVELS1
        out  r4, BOX
        halt
"""


def table():
    """How lane 1 (the strong one) and lane 2 are driven, and in the four highest bits their levels"""
    out = []
    for k in range(STEPS):
        strong, weak = k // 3 - 1, k % 3 - 1
        w = 0
        for lane, x in ((1, strong), (2, weak)):
            w |= (8 << 4 * lane if x else 0) | (1 << 12 + lane if x > 0 else 0)
        out.append(w)
    return out


def image(rest):
    e1, e3 = R.eng(1, 0) & 0xFF, R.eng(3, 0) & 0xFF
    text = FIRMWARE.replace(".space", "\n".join(f".word {w}" for w in table()))
    return basm(text, origin=0, consts=dict(STEPS=STEPS, REST=rest, LEVELS1=e1 + R.E_PC, LEVELS3=e3 + R.E_PC, PULL3=e3 + R.E_LANECFG, STATUS3=e3 + R.E_STATUS,
                                            RX3=e3 + R.E_RXFIFO, BOX=R.MBOX & 0xFF))[0]


def begin(end):
    """What the host does before the first message"""
    end.write(R.eng(1, 0), [0])
    end.write(R.glob(R.G_PINSEL) + 4, [R.pinsel(3, 1), R.pinsel(3, 2)])
    end.setup_engine(3, assemble(".wrap_target\nin l0\n.wrap"), div=8, shift=R.shift_cfg(tx_bits=0, rx_bits=0, autopull=False, autopush=True), lanein0=R.lane_in(B.HEAR, B.HEAR))
    end.write(R.SRAM_BASE, image(end.send[3]))
    end.write(R.glob(R.G_CTRL), [0x508])


def finish(end, limit=400):
    """The step that the chip has chosen, None if it didn't come to an end"""
    for _ in range(limit):
        if end.read(R.glob(R.MBOX_STAT)) & 0x80:
            return end.read(R.glob(R.MBOX))
        end.clock(2000)


if __name__ == "__main__":
    print(len(image(13)), "words")
