"""Any old monitor shows what an unknown device says. No computer: the chip draws the picture itself.

The chip listens to a device whose protocol it was taught (teach/) and shows its last seven messages, the newest one inverted at the bottom, as a VGA picture
of 640 x 480 points, 60 times a second. Sixteen bits are four figures.

  engine 3     makes the pulses that keep the monitor in step: 525 lines of 31.8 us. It needs one word for every 15 lines
  engine 0     waits for the picture's beginning and shifts out the points of the letters in each of 228 lines, as wide as the messages allow
  engine 1     listens to the device
  engine 2     notices when it is silent, so that a message that was broken off is forgotten (teach/silence.py)
  byte-engine  draws: while a line of the letters goes out four times, it works out the next one

The pins are those of the usual VGA board for Tiny Tapeout chips (Tiny VGA Pmod, on uio), the device is at ui0 to ui2."""

import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach", "../kin")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import Board, R  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from braavos.bitasm import assemble as bitasm  # noqa: E402
from braavos.byteasm import assemble as byteasm  # noqa: E402
from kin import taught  # noqa: E402
from silence import watch  # noqa: E402

RED1, GREEN1, BLUE1, VSYNC, RED0, GREEN0, BLUE0, HSYNC = range(8)       # of the Pmod
ROWS, THICK = 7, 4                                              # messages on the screen, lines of the screen for one of a letter
LINES = THICK * (8 * ROWS + 1)                                  # (the first four are empty)
FIGURES = """
.###.|..#..|.###.|#####|...#.|#####|..##.|#####|.###.|.###.|.###.|####.|.###.|###..|#####|#####
#...#|.##..|#...#|...#.|..##.|#....|.#...|....#|#...#|#...#|#...#|#...#|#...#|#..#.|#....|#....
#..##|..#..|....#|..#..|.#.#.|####.|#....|...#.|#...#|#...#|#...#|#...#|#....|#...#|#....|#....
#.#.#|..#..|...#.|...#.|#..#.|....#|####.|..#..|.###.|.####|#####|####.|#....|#...#|####.|####.
##..#|..#..|..#..|....#|#####|....#|#...#|.#...|#...#|....#|#...#|#...#|#....|#...#|#....|#....
#...#|..#..|.#...|#...#|...#.|#...#|#...#|.#...|#...#|...#.|#...#|#...#|#...#|#..#.|#....|#....
.###.|.###.|#####|.###.|...#.|.###.|.###.|.#...|.###.|.##..|#...#|####.|.###.|###..|#####|#....
"""

SYNC = """
.wrap_target
        out  l1 tsr side 0 [7]
        nop  [6]
        set  l0=1 [7]
        ld   x 11
w:      nop  [6]
        jmp  x-- w
        nop  [4]
.wrap
"""
POINTS = """
.wrap_target
        wait fall l2
        ld   y {above}
skip:   wait fall l1
        jmp  y-- skip
        ld   y {lines}
line:   wait fall l1 resync
        ld   x {left}
in:     jmp  x-- in
        ld   x {points}
point:  out  l0 tsr
        jmp  x-- point
        set  l0=0
        jmp  y-- line
.wrap
"""

VARS = "LEFTOVER ROW MANY FRESH VS WP FILL FILLED FULL RP END FB MASK NP NOW NEXT K G N L".split()
FIRMWARE = """
        jal  r7, main
        .data
; ------------------------------------------------------------------------------- a picture
main:
frame:  ld   r1, [r0+FRESH]             ; a new message is shown from the next picture on, never in the middle of one
        cmpi r1, 0
        beq  same
        st   r0, [r0+FRESH]
        ld   r1, [r0+ROW]               ; the oldest line's place for the message, and that place is free
        addi r2, r1, 1
        cmpi r2, 7
        bne  round
        ldi  r2, 0
round:  st   r2, [r0+ROW]
        ldi  r2, PLACES
        add  r1, r2
        ld   r3, [r1]
        ld   r2, [r0+FULL]
        st   r2, [r1]
        st   r3, [r0+FULL]
        ld   r1, [r0+MANY]
        cmpi r1, 7
        beq  same
        addi r1, r1, 1
        st   r1, [r0+MANY]
same:   ld   r2, [r0+NOW]               ; the first four lines are empty
        ldi  r1, {twice}
clear:  st   r0, [r2]
        addi r2, r2, 1
        addi r1, r1, -1
        bne  clear
        st   r0, [r0+K]
        st   r0, [r0+G]
        ldi  r1, {strips}
        st   r1, [r0+N]
; what the next line of letters is made of
strip:  ld   r1, [r0+NEXT]
        st   r1, [r0+NP]
        ld   r1, [r0+ROW]
        ld   r2, [r0+K]
        add  r1, r2
        cmpi r1, 7
        bcs  under
        addi r1, r1, -7
under:  ldi  r2, PLACES
        add  r1, r2
        ld   r1, [r1]
        st   r1, [r0+RP]
        addi r1, r1, {count}
        st   r1, [r0+END]
        st   r0, [r0+MASK]
        ldi  r3, NOTHING
        ld   r1, [r0+K]                 ; no message yet?
        ld   r2, [r0+MANY]
        add  r1, r2
        cmpi r1, 7
        bcs  empty
        ld   r3, [r0+G]
        shli r3, 4
        ldi  r1, FONT
        add  r3, r1
        ld   r1, [r0+K]                 ; the newest one is inverted
        cmpi r1, 6
        bne  empty
        ldi  r1, 0
        addi r1, r1, -1
        st   r1, [r0+MASK]
empty:  st   r3, [r0+FB]
        ldi  r1, {thick}
        st   r1, [r0+L]
; a line of the screen goes out, and a part of the next strip is worked out
line:   ld   r3, [r0+NOW]
        ldi  r4, {count}
        b    emit
spare:  jal  r6, ear                    ; (the queue is nearly full, so there is time for the longer question)
emit:   jal  r6, poll
        in   r1, TX0                    ; how many are waiting
        cmpi r1, 3
        bcc  spare
        ld   r1, [r3]                   ; two words, the points of 160 clocks
        out  r1, TX0
        ld   r1, [r3+1]
        out  r1, TX0
        addi r3, r3, 2
        addi r4, r4, -1
        bne  emit
{words}        ld   r1, [r0+L]
        addi r1, r1, -1
        st   r1, [r0+L]
        bne  line
        ld   r1, [r0+NOW]
        ld   r2, [r0+NEXT]
        st   r2, [r0+NOW]
        st   r1, [r0+NEXT]
        ld   r1, [r0+G]
        addi r1, r1, 1
        andi r1, 7
        st   r1, [r0+G]
        bne  sameone
        ld   r1, [r0+K]
        addi r1, r1, 1
        st   r1, [r0+K]
sameone: ld  r1, [r0+N]
        addi r1, r1, -1
        st   r1, [r0+N]
        bne  strip
        b    frame
; one word of the device: four figures of five points, two empty points before each, four at the end
word:   jal  r6, poll
        ld   r4, [r0+RP]
        ld   r1, [r0+END]
        sub  r1, r4
        beq  done
        addi r1, r4, 1
        st   r1, [r0+RP]
        ld   r4, [r4]
        ld   r3, [r0+NP]
        ld   r2, [r0+FB]
        mov  r1, r4
        shri r1, 12
        add  r1, r2
        ld   r5, [r1]
        shli r5, 7
        mov  r1, r4
        shri r1, 8
        andi r1, 15
        add  r1, r2
        ld   r1, [r1]
        or   r5, r1
        shli r5, 2
        ld   r1, [r0+MASK]
        xor  r5, r1
        st   r5, [r3]
        mov  r1, r4
        shri r1, 4
        andi r1, 15
        add  r1, r2
        ld   r5, [r1]
        shli r5, 7
        mov  r1, r4
        andi r1, 15
        add  r1, r2
        ld   r1, [r1]
        or   r5, r1
        shli r5, 4
        ld   r1, [r0+MASK]
        xor  r5, r1
        st   r5, [r3+1]
        addi r3, r3, 2
        st   r3, [r0+NP]
done:   jr   r7
; ------------------------------------------------------------------------------- has the device said a word?
poll:   in   r1, STATUS1
        andi r1, 0x20
        beq  back
heard:  ld   r2, [r0+WP]
        in   r1, RX1
        st   r1, [r2]
        addi r2, r2, 1
        st   r2, [r0+WP]
        ld   r1, [r0+FILLED]
        sub  r1, r2
        bne  back
{again}        ld   r1, [r0+FILL]              ; a whole message: the next one goes where the last one was, if that was not shown yet
        ld   r2, [r0+FULL]
        st   r1, [r0+FULL]
        st   r1, [r0+FRESH]
        st   r2, [r0+FILL]
        st   r2, [r0+WP]
        addi r2, r2, {count}
        st   r2, [r0+FILLED]
back:   jr   r6
; the same, and is something unfinished? And the monitor's pulses want a word for every 15 lines
ear:    in   r1, STATUS1
        andi r1, 0x20
        bne  heard
        in   r1, STATUS3
        andi r1, 0x40
        bne  hush
        ld   r2, [r0+VS]
        ldi  r1, 0
        addi r1, r1, -1
        cmpi r2, 0
        bne  high
        shli r1, 2                      ; two lines low
high:   out  r1, TX3
        addi r2, r2, 1
        cmpi r2, 35
        bne  vs
        ldi  r2, 0
vs:     st   r2, [r0+VS]
hush:   in   r1, BITS1                  ; a message that is not finished?
        andi r1, 31
        bne  part
        ld   r1, [r0+WP]
        ld   r2, [r0+FILL]
        sub  r1, r2
        beq  back
part:   in   r1, LANES2                 ; and silence (asked second, or the first bit of a new one would be taken for old)
        beq  back
        ld   r1, [r0+FILL]
        st   r1, [r0+WP]
{anew}        jr   r6
"""
ANEW = """        ldi  r1, 2                      ; the listener begins anew
        out  r1, CTRL1
""" + "        in   r1, RX1                    ; (and forgets what it took for a message in the silence)\n" * 4


def font():
    """[line of the letter * 16 + figure]: five points, the eighth line is empty"""
    lines = FIGURES.split()
    return [int("".join("01"[c == "#"] for c in figure), 2) for line in lines for figure in line.split("|")] + [0] * 16


def wide(count):
    """Clocks for one point of a letter: 32 points for each word, together at most 1525 clocks"""
    return min(1440 // (32 * count), 10)


def image(count, listen, change=()):
    """(SRAM, names)"""
    assert 1 <= count <= 8
    names, at, data = {}, 1, []
    for name, ws in [(v, [0]) for v in VARS] + [("PLACES", [0] * 7), ("BUFFER", [0] * 4 * count), ("FONT", font()), ("STORE", [0] * 9 * count)]:
        names[name], at, data = at, at + len(ws), data + ws
    names["NOTHING"] = names["FONT"] + 7 * 16
    for name, v in dict(WP=names["STORE"], FILL=names["STORE"], FILLED=names["STORE"] + count, FULL=names["STORE"] + count, NOW=names["BUFFER"], NEXT=names["BUFFER"] + 2 * count).items():
        data[names[name] - 1] = v
    data[names["PLACES"] - 1:names["PLACES"] + 6] = [names["STORE"] + k * count for k in range(2, 9)]
    ports = dict(STATUS0=R.E_STATUS, TX0=R.E_TXFIFO, CTRL1=R.eng(1, 0) & 0xFF, STATUS1=R.eng(1, R.E_STATUS) & 0xFF, RX1=R.eng(1, R.E_RXFIFO) & 0xFF,
                 BITS1=R.eng(1, 0x18) & 0xFF, LANES2=R.eng(2, 0x19) & 0xFF, STATUS3=R.eng(3, R.E_STATUS) & 0xFF, TX3=R.eng(3, R.E_TXFIFO) & 0xFF)
    text = FIRMWARE.format(count=count, twice=2 * count, strips=8 * ROWS + 1, thick=THICK, words="        jal  r7, word\n" * math.ceil(count / THICK), again=ANEW if listen else "", anew=ANEW)
    text = text.replace("        .data\n", "".join(f"        .word {w}\n" for w in data))
    for old, new in change:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    code, labels = byteasm(text, origin=0, consts={**names, **ports})
    assert len(code) <= 512, len(code)
    return code, {**labels, **names}


class Screen(Board):
    """The chip with its program, a device on ui0 to ui2 and a monitor on uio"""

    def __init__(self, lesson, change=(), sync=SYNC, chip=CHIP):
        super().__init__(chip, TOP, uio_in=0, ena=1)
        self.lesson = lesson
        self.code, self.names = image(lesson.p.count, bool(lesson.listen), change)
        self.wire(lesson.p.rest)
        self.write(R.glob(R.G_CTRL), 0x210)
        self.write(0, self.code)
        above = 35 + (480 - LINES) // 2
        count = lesson.p.count
        w = wide(count)
        points = bitasm(POINTS.format(above=above - 2, lines=LINES - 1, points=32 * count - 1, left=round((229 + 114 + (1525 - 32 * count * w) / 2) / (w / 2)) - 4))
        self.setup_engine(3, bitasm(sync), div=15, frac=66, shift=R.shift_cfg(tx_bits=15, tx_lsb=True), lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
        self.setup_engine(0, points, div=w // 2, frac=128 * (w % 2), shift=R.shift_cfg(tx_bits=0, tx_lsb=False), lanecfg=R.lane_cfg({0: {"oe"}}),
                          lanein0=R.lane_in(31, R.uo(0)), lanein1=R.lane_in(R.uo(1), 31))
        self.write(R.eng(3, R.E_PC), [3])
        self.write(R.eng(0, R.E_PC), [0])
        for pin, (e, lane) in {HSYNC: (3, 0), VSYNC: (3, 1), 8: (3, 0), 9: (3, 1), **{c: (0, 0) for c in (RED1, GREEN1, BLUE1, RED0, GREEN0, BLUE0)}}.items():
            self.write(R.glob(R.G_PINSEL + pin), [R.pinsel(e, lane)])
        pins = [R.ui(i) for i in range(3)]
        ear, level = taught(1, lesson.words, pins + [31] * 5)
        for a, ws in [*ear, (R.eng(1, R.E_PC), [level])]:
            self.write(a, ws)
        watch(self, 2, lesson.p, pins)
        self.write(R.glob(R.G_CTRL), 0x10F)

    def wire(self, v):
        self.ui = v[0] | v[1] << 1 | v[2] << 2
        self.sim.ui_in = self.spi | self.ui

    def run(self, clocks, plan=()):
        """The device does `plan` [(ns from now, levels)], in its order. -> [(clock, uio pins)] from now on, whenever they change"""
        s, end, start = self.sim, self.n + clocks, self.ns
        pins, plan = s.uio_out, list(plan)
        out = [(self.n, pins)]
        while self.n < end:
            while plan and start + plan[0][0] <= self.ns:
                self.wire(plan.pop(0)[1])
            stop = min(end, max(self.n + 1, -int(-(start + plan[0][0]) * 60e6 // 1e9))) if plan else end
            self.n += s.quiet(stop - self.n)
            if s.uio_out != pins:
                pins = s.uio_out
                out.append((self.n, pins))
        return out


if __name__ == "__main__":
    for c in range(1, 9):
        print(c, len(image(c, False)[0]), len(image(c, True)[0]))
    print(re.sub("0", ".", "\n".join(f"{x:05b}" for x in font()[0:112:16])))
