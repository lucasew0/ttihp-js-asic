"""The chip finds out by itself where the middle is.

What HEAR sees of the other end is only a third of the supply, around the middle. No data sheet says exactly where an input changes its mind. Two more pins with
resistors (3.3k and 10k) at HEAR, each high, low or let go, move the level in nine steps. Both ends send a slow square wave at the same time; each tries all steps, notes
at which of them it sees the other one go up and down, takes the middle of those and goes on sending for a while, so that the other one finds its step too.

An end that is alone must go on waiting. What it sends itself is not taken away quite, and where a quiet wire stands just at the pin's level there is noise. So only a clean edge
counts, and only while its own wave stands still. (The first
version took them for the other end in 10 of 40 cases if that one was switched on some milliseconds later, and ended.)"""

import both as B  # isort: skip  (first: it sets the paths)
from both import R, assemble
from braavos.byteasm import assemble as basm

STEPS = 9
FIRMWARE = """
        jal  r7, main
FIRST:  .word 0
LAST:   .word 0
LOW:    .word 99                       ; the lowest and the highest step of several scans
HIGH:   .word 0
COUNT:  .word 6
GOOD:   .word 0xFFFF
LEFT:   .word 40
CHANCE: .word 0
TABLE:  .space
main:   ldi  r6, 0
        in   r1, TIMER                  ; two chips are never switched on on the same clock
        st   r1, [r0+CHANCE]
scan:   ld   r1, [r0+CHANCE]            ; our wave moves by one word or not, by chance, so that the two waves don't stay side by side
        mov  r2, r1
        shli r2, 2
        add  r1, r2
        addi r1, r1, 1
        st   r1, [r0+CHANCE]
        shri r1, 15
        add  r6, r1
        ldi  r4, 0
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
        mov  r1, r6
        andi r1, 1
        bne  skip                       ; our own wave has just moved in this word. In the next one it stands still:
        mov  r1, r5                     ; one edge in such a word can't be ours
        addi r1, r1, 1
        and  r1, r5
        beq  edge                       ; it has the form 0..01..1,
        li   r1, 0xFFFF
        sub  r1, r5
        mov  r5, r1
        addi r1, r1, 1
        and  r1, r5
        bne  skip                       ; or 1..10..0, or it is noise
edge:   cmpi r5, 3
        bcs  skip                       ; one bit alone at an end is noise too
        shri r5, 14
        bne  skip
        ldi  r2, 3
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
        sub  r2, r1                     ; one or two steps can be noise, where the wire stands just at the pin's level
        cmpi r2, 2
        bcs  scan
        ld   r2, [r0+LOW]
        mov  r3, r1
        sub  r3, r2
        bcc  high
        st   r1, [r0+LOW]
high:   ld   r1, [r0+LAST]
        ld   r2, [r0+HIGH]
        mov  r3, r1
        sub  r3, r2
        bcs  count
        st   r1, [r0+HIGH]
count:  ld   r1, [r0+COUNT]             ; one scan misses a step now and then, where the other wave moves just between two words
        addi r1, r1, -1
        st   r1, [r0+COUNT]
        bne  scan
        ld   r1, [r0+LOW]
        ld   r2, [r0+HIGH]
        add  r1, r2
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
                                            RX3=e3 + R.E_RXFIFO, BOX=R.MBOX & 0xFF, TIMER=R.glob(R.TIMER) & 0xFF))[0]


def begin(end):
    """What the host does before the first message. If one end has lost its power, both hosts have to do it again"""
    end.write(R.eng(1, 0), [0])
    end.write(R.glob(R.G_PINSEL) + 4, [R.pinsel(3, 1), R.pinsel(3, 2)])
    end.setup_engine(3, assemble(".wrap_target\nin l0\n.wrap"), div=8, shift=R.shift_cfg(tx_bits=0, rx_bits=0, autopull=False, autopush=True), lanein0=R.lane_in(B.HEAR, B.HEAR))
    end.write(R.SRAM_BASE, image(end.send[3]))
    end.write(R.glob(R.G_CTRL), [0x508])


def finish(end, limit=800):
    """The step that the chip has chosen, None if it didn't come to an end"""
    for _ in range(limit):
        if end.read(R.glob(R.MBOX_STAT)) & 0x80:
            return end.read(R.glob(R.MBOX))
        end.clock(2000)


if __name__ == "__main__":
    print(len(image(13)), "words")
