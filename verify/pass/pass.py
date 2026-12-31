"""One chip teaches another: a chip that has learned a device's driver hands it to a blank chip over one wire.

Everything in `teach/` (idea 58): a device's first message is a lesson, and the chip runs it. Here the chip can also do the opposite. When the pass pin
(uio4) is raised, the byte-engine reads the lesson it holds and puts it out on uio5 as the very waveform a device would send, so a second chip, that has
never seen the device, learns it. A whole row of chips can be set up this way, each teaching the next, with no computer anywhere. The emitter's rule is in
`reference.py`, proved to make exactly idea 58's lesson.

  pin       uio4 high (a button, or the next chip pulling it): pass the lesson on, on uio5. uio0 to uio3 stay the device's, as in `teach/`
  how       in cells of one clock-unit: six lows, the mark (four highs), two lows, then for each bit of the lesson a high, the bit, a low; then lows
  engine    the free engine 3 watches the pin; engine 1 (the one that plays the device) is borrowed to stream the cells while the lesson is passed on"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "teach"), os.path.join(HERE, "..")]

import teach as T  # noqa: E402  (first: it sets the paths)
from teach import R, UNIT  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

NAMES = T.NAMES + ["PTR", "LEFTW", "PP", "NPACK"]
GO = R.uio(4)                           # the pass pin
OUTW = R.uio(5)                         # the wire the lesson goes out on

WATCH = """
.wrap_target
        wait rise l0 resync
        ld   x 15
wloop:  in   l0
        jmp  x-- wloop
.wrap
"""

EMIT = """
; the pass pin was raised. First build the whole cell stream in free SRAM (no clock to race), then feed it to engine 1, which streams it out on uio5.
emit:   li   r1, PACK
        st   r1, [r0+PP]
        ldi  r4, 0
        ldi  r5, 0
        ldi  r6, 6
lead:   ldi  r1, 0
        call put
        addi r6, r6, -1
        bne  lead
        ldi  r6, 4
mark:   ldi  r1, 1
        call put
        addi r6, r6, -1
        bne  mark
        ldi  r6, 2
gap:    ldi  r1, 0
        call put
        addi r6, r6, -1
        bne  gap
        ld   r1, [r0+END]
        st   r1, [r0+LEFTW]
        li   r1, BUF
        st   r1, [r0+PTR]
word:   ld   r3, [r0+PTR]
        ld   r3, [r3]
        ldi  r6, 16
abit:   ldi  r1, 1
        call put
        mov  r1, r3
        shri r1, 15
        andi r1, 1
        call put
        ldi  r1, 0
        call put
        shli r3, 1
        addi r6, r6, -1
        bne  abit
        ld   r1, [r0+PTR]
        addi r1, r1, 1
        st   r1, [r0+PTR]
        ld   r1, [r0+LEFTW]
        addi r1, r1, -1
        st   r1, [r0+LEFTW]
        bne  word
        ldi  r6, 40
tail:   ldi  r1, 0
        call put
        addi r6, r6, -1
        bne  tail
pad:    cmpi r5, 0
        beq  packed
        ldi  r1, 0
        call put
        b    pad
packed: ld   r1, [r0+PP]              ; how many cells-words were built
        li   r2, PACK
        sub  r1, r2
        st   r1, [r0+NPACK]
        ; engine 1 becomes a plain streamer on uio5
        out  r0, CTRL1
        li   r3, 0x4020
        li   r1, {stream}
        st   r1, [r3]
        out  r0, START1
        out  r0, WRAP1
        li   r1, {unit}
        out  r1, DIV1
        out  r0, FRAC1
        li   r1, {eshift}
        out  r1, SHIFT1
        li   r1, {elanes}
        out  r1, LANES1
        out  r0, LEVELS1
        li   r1, {opin}
        out  r1, OUTPIN
        ldi  r1, 1
        out  r1, CTRL1
        li   r3, PACK                  ; feed the built words, as fast as the queue takes them
        ld   r6, [r0+NPACK]
feed:   in   r2, STATUS1
        andi r2, 0x40
        bne  feed
        ld   r1, [r3]
        out  r1, TX1
        addi r3, r3, 1
        addi r6, r6, -1
        bne  feed
drain:  in   r2, STATUS1               ; let the queue empty before the pin is let go
        andi r2, 0x40
        bne  drain
        li   r6, 4000
settle: addi r6, r6, -1
        bne  settle
        out  r0, CTRL1
        out  r0, OUTPIN
        in   r1, RX3                   ; clear the pin watcher and arm it again
        out  r0, START3
        ldi  r1, 1
        out  r1, CTRL3
        jal  r7, begin

; one cell, r1 is 1 (high) or 0 (low); packs 16 into a word kept in SRAM at PP, r4 the word so far, r5 how many
put:    shli r4, 1
        or   r4, r1
        addi r5, r5, 1
        cmpi r5, 16
        bcs  pdone
        ld   r2, [r0+PP]
        st   r4, [r2]
        addi r2, r2, 1
        st   r2, [r0+PP]
        ldi  r4, 0
        ldi  r5, 0
pdone:  ret
"""

# At the top of the loop, if the pass pin was seen, go and emit
TOP = ("top:    in   r1, STATUS\n",
       "top:    in   r1, STATUS3\n        andi r1, 0x20\n        beq  noton\n        ld   r1, [r0+GOOD]\n        beq  noton\n        b    emit\nnoton:  in   r1, STATUS\n")

CHANGES = (TOP, ("        b    learn\n", "        jal  r7, learn\n"),
           ("learn:  out  r0, CTRL1\n", EMIT + "learn:  out  r0, CTRL1\n"))


def ports():
    e3 = R.eng(3, 0) & 0xFF
    return dict(STATUS3=e3 + R.E_STATUS, RX3=e3 + R.E_RXFIFO, START3=e3 + R.E_START, CTRL3=e3,
                OUTPIN=R.G_PINSEL + OUTW)


def image(change=()):
    stream = assemble("out l0 tsr").words[0]
    extra = dict(stream=stream, unit=UNIT, eshift=R.shift_cfg(tx_bits=16, tx_lsb=False, autopush=False),
                 elanes=R.lane_cfg({0: {"oe"}}), opin=R.pinsel(1, 0))
    fw = T.FIRMWARE
    for old, new in CHANGES + tuple(change):
        assert fw.count(old) == 1, old
        fw = fw.replace(old, new)
    return _build(fw, extra)


def _build(fw, extra):
    names = {n: 1 + i for i, n in enumerate(NAMES)}
    pr = {**teach_ports(), **ports()}
    text = fw.format(magic=T.MAGIC, rest=T.HEAD + 2, head=T.HEAD, own=R.uo(T.SCRATCH), pull=assemble("pull").words[0], **extra)
    from braavos.byteasm import assemble as basm
    src = text.replace(".space", "\n".join([".word 0"] * len(NAMES)))
    size = len(basm(src, origin=0, consts={**names, **pr, "PACK": 0})[0])  # PACK's value can't change the code's length
    pack = size + 1                                                        # the cell stream is built just above the code, below BUF
    code, labels = basm(src, origin=0, consts={**names, **pr, "PACK": pack})
    assert len(code) <= pr["BUF"], len(code)
    labels["PACK"], labels["CELLS_MAX"] = pack, pr["BUF"] - pack
    return code, {**labels, **pr, **names}, len(code)


def teach_ports():
    e0, e1 = R.eng(0, 0) & 0xFF, R.eng(1, 0) & 0xFF
    return dict(STATUS=e0 + R.E_STATUS, FLAGS=e0 + R.E_FLAGS, RX=e0 + R.E_RXFIFO, CTRL1=e1, START1=e1 + R.E_START, WRAP1=e1 + 2, DIV1=e1 + R.E_DIV_INT,
                FRAC1=e1 + 4, SHIFT1=e1 + 5, CODE1=e1 + 6, LANES1=e1 + 7, IN1=e1 + 8, IN1B=e1 + 9, SIDE1=e1 + 10, STATUS1=e1 + R.E_STATUS,
                TX1=e1 + R.E_TXFIFO, RX1=e1 + R.E_RXFIFO, LEVELS1=e1 + R.E_PC, PIN1=R.G_PINSEL + 1, PIN2=R.G_PINSEL + 2, PIN3=R.G_PINSEL + 3,
                PINS=R.G_PINSEL + R.uo(T.SCRATCH), KNOWN=0xB2, BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, CRCLO=0x95, CRCHI=0x96, BUF=512 - T.HEAD - 32 - 2)


def start(board, change=()):
    code, names, _ = image(change)
    board.write(R.glob(R.G_CTRL), 0x200)                  # an earlier program must not run on while it is written over (granted/ saw it)
    board.write(R.SRAM_BASE, code)
    board.setup_engine(0, assemble(T.EAR), div=UNIT // 2, shift=R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False), lanein0=R.lane_in(R.uio(0)))
    board.setup_engine(3, assemble(WATCH), div=UNIT, shift=R.shift_cfg(rx_bits=16, autopush=True), lanein0=R.lane_in(GO))
    board.write(0x8090, [31 | 1 << 6 | 1 << 9, 0x1DB7, 0x04C1, 0xFFFF, 0xFFFF])
    board.write(R.glob(R.G_CTRL), 0x501 | 1 << 3)          # engines 0 and 3 run too
    return names


if __name__ == "__main__":
    print(image()[2], "of 512 words")
