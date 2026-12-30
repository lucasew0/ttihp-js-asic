"""The phone answers: what somebody types on it, the chip says to the device.

The phone sings in the one-tone kind of ggwave with a fixed length: every half byte is one of 16 tones, 1125 to 1828 Hz, and Reed-Solomon bytes follow. There
is no mark for the beginning. On the chip's pin is a small microphone with a comparator, so all that the chip gets is whether the air is pressed or not.

  engine 0     looks at the pin 24,000 times a second and hands on 16 looks as a word
  byte-engine  compares every look with 32 square waves, 16 tones and the same a quarter of a turn later, and adds up over a window of one, two or three
               frames (a tone lasts three windows). The tone that fits best is a half byte. After each window: are the last tones, every third one, a word
               of the code, or one wrong byte away from it? Then this was the message, and its hexadecimal digits go to engine 1
  engine 1     says it to the device in whatever protocol it was given

The format is ggwave's (Georgi Gerganov, MIT licence), read from its source; no code is taken from it."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach", "../kin", "../sing")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import CLOCK_NS, Board, R  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from kin import taught  # noqa: E402
from plug import Socket  # noqa: E402
from sing import ecc  # noqa: E402

SPEEDS = {"normal": 3, "fast": 2, "fastest": 1}         # frames in a window
LOOK = "in l0\n"
EAR = 7                                                 # uio7: the microphone's comparator

FIRMWARE = """
        jal  r7, main
        .data
main:   st   r0, [r0+TIME]
        call empty
wait:   in   r1, STATUS0
        andi r1, 0x20
        beq  wait
        in   r1, RX0
        st   r1, [r0+LOOKS]
        ldi  r1, ACC
        st   r1, [r0+PLACE]
        li   r1, 3072                   ; tone 0: 24 turns in 512 looks
        st   r1, [r0+PACE]
        ld   r1, [r0+TIME]              ; where its wave is now, in 32nds of a turn
        shli r1, 3
        mov  r2, r1
        shli r2, 1
        add  r1, r2
        st   r1, [r0+TURN]
tone:   ld   r4, [r0+TURN]
        call fit
        ld   r4, [r0+TURN]
        addi r4, r4, 8
        call fit
        ld   r1, [r0+TURN]
        ld   r2, [r0+TIME]
        add  r1, r2
        st   r1, [r0+TURN]
        ld   r1, [r0+PACE]
        ldi  r2, 128
        add  r1, r2
        st   r1, [r0+PACE]
        ld   r1, [r0+PLACE]
        cmpi r1, ACC_END
        bne  tone
        ld   r1, [r0+TIME]
        addi r1, r1, 1
        st   r1, [r0+TIME]
        cmpi r1, {words}
        bne  wait
; the window is over: which tone was it?
        st   r0, [r0+TIME]
        ldi  r3, ACC
        ldi  r6, 0
        ldi  r5, 0                      ; the best so far, and in r6 which one
best:   ld   r1, [r3]
        cmpi r1, 0
        bpl  one
        mov  r2, r1
        ldi  r1, 0
        sub  r1, r2
one:    ld   r2, [r3+1]
        cmpi r2, 0
        bpl  two
        sub  r1, r2
        sub  r1, r2
two:    add  r1, r2
        mov  r2, r5
        sub  r2, r1
        bpl  less
        mov  r5, r1
        mov  r6, r3
less:   addi r3, r3, 2
        cmpi r3, ACC_END
        bne  best
        ldi  r1, ACC
        sub  r6, r1
        shri r6, 1
        call empty
        ldi  r3, TONES                  ; all tones move up by one
        ldi  r2, {past}
move:   ld   r1, [r3+1]
        st   r1, [r3]
        addi r3, r3, 1
        addi r2, r2, -1
        bne  move
        st   r6, [r3]
        ldi  r3, TONES
        ldi  r4, BYTES
        ldi  r5, {bytes}
pair:   ld   r1, [r3]
        ld   r2, [r3+3]
        shli r2, 4
        or   r1, r2
        st   r1, [r4]
        addi r3, r3, 6
        addi r4, r4, 1
        addi r5, r5, -1
        bne  pair
; a word of the code? Its polynomial must be 0 at 1, 2, 4, 8, ...
check:  ldi  r5, 0
        ldi  r6, 0
root:   ldi  r1, 0
        ldi  r3, BYTES
next:   mov  r4, r5
twice:  beq  enough
        shli r1, 1
        mov  r2, r1
        shri r2, 8
        beq  small
        li   r2, 0x11D
        xor  r1, r2
small:  addi r4, r4, -1
        b    twice
enough: ld   r2, [r3]
        xor  r1, r2
        addi r3, r3, 1
        cmpi r3, BYTES_END
        bne  next
        or   r6, r1
        ldi  r3, SIGNS
        add  r3, r5
        st   r1, [r3]
        addi r5, r5, 1
        cmpi r5, {ecc}
        bne  root
        cmpi r6, 0
        beq  whole
; one wrong byte can be found: each of the values is then the one before it times the byte's place
        ldi  r6, BYTES_END
        ldi  r1, 1
place:  st   r1, [r0+WHERE]
        addi r6, r6, -1
        cmpi r6, BYTES
        bcs  no
        ldi  r5, SIGNS
times:  ld   r1, [r5]
        ld   r2, [r0+WHERE]
        call mul
        ld   r1, [r5+1]
        sub  r1, r3
        bne  other
        addi r5, r5, 1
        cmpi r5, SIGNS_END
        bne  times
        ld   r1, [r6]
        ldi  r5, SIGNS
        ld   r2, [r5]
        xor  r1, r2
        st   r1, [r6]
        b    whole
other:  ld   r1, [r0+WHERE]
        ldi  r2, 2
        call mul
        mov  r1, r3
        b    place
; and only hexadecimal digits count
whole:  ldi  r3, BYTES
hex:    ld   r1, [r3]
        mov  r2, r1
        ldi  r4, 48
        sub  r1, r4
        cmpi r1, 10
        bcs  good
        ldi  r4, 32
        or   r2, r4
        ldi  r4, 97
        sub  r2, r4
        cmpi r2, 6
        bcc  no
good:   addi r3, r3, 1
        cmpi r3, TEXT_END
        bne  hex
        b    yes
no:     jal  r7, wait
yes:    ldi  r3, BYTES
        ldi  r5, TONES                  ; first all words, since the device may be faster than this
say:    ldi  r2, 0
digit:  ld   r1, [r3]
        shli r2, 4
        mov  r4, r1
        andi r4, 0x40                   ; a letter, small or big
        beq  figure
        addi r1, r1, 9
figure: andi r1, 15
        or   r2, r1
        addi r3, r3, 1
        mov  r1, r3
        ldi  r4, BYTES
        sub  r1, r4
        andi r1, 3
        bne  digit
        st   r2, [r5]
        addi r5, r5, 1
        cmpi r3, TEXT_END
        bne  say
        out  r0, CTRL1
        ldi  r3, TONES
push:   in   r1, STATUS1
        andi r1, 0x40
        bne  push
        ld   r1, [r3]
        out  r1, TX1
        addi r3, r3, 1
        cmpi r3, FULL                   ; the queue is full, or this was all: begin
        bne  more
        ldi  r1, 1
        out  r1, CTRL1
more:   cmpi r3, WORDS_END
        bne  push
        ldi  r3, TONES                  ; the same message must not count twice
        ldi  r2, {all}
forget: st   r0, [r3]
        addi r3, r3, 1
        addi r2, r2, -1
        bne  forget
        jal  r7, wait

; how many of the 16 looks differ from a wave with pace PACE that begins at r4 32nds of a turn? Added to the number at PLACE
fit:    shli r4, 11
        ld   r2, [r0+LOOKS]
        ld   r5, [r0+PACE]
        ld   r3, [r0+PLACE]
        ld   r3, [r3]
        ldi  r6, 16
look:   mov  r1, r4
        xor  r1, r2
        shri r1, 15
        add  r3, r1
        add  r4, r5
        shli r2, 1
        addi r6, r6, -1
        bne  look
        ld   r1, [r0+PLACE]
        st   r3, [r1]
        addi r1, r1, 1
        st   r1, [r0+PLACE]
        ret
mul:    ldi  r3, 0
        cmpi r2, 0
bits:   beq  back
        mov  r4, r2
        andi r4, 1
        beq  not
        xor  r3, r1
not:    shli r1, 1
        mov  r4, r1
        shri r4, 8
        beq  short
        li   r4, 0x11D
        xor  r1, r4
short:  shri r2, 1
        b    bits
back:   ret
empty:  ldi  r3, ACC
        li   r1, {half}
clear:  st   r1, [r3]
        addi r3, r3, 1
        cmpi r3, ACC_END
        bne  clear
        ret
"""


def image(lesson, speed="normal", change=()):
    """(SRAM, [(address, words)] for the engines, names). `lesson`: what engine 1 has to be, see teach/lesson.py"""
    words = lesson.talk or lesson.p.count
    length, window = 4 * words, SPEEDS[speed]
    size = length + ecc(length)
    names, at = {}, 1
    for name, n in (("TIME", 1), ("LOOKS", 1), ("PLACE", 1), ("PACE", 1), ("TURN", 1), ("WHERE", 1), ("SIGNS", ecc(length)), ("BYTES", size), ("ACC", 32), ("TONES", 6 * size - 2)):
        names[name], at = at, at + n
    names |= dict(ACC_END=names["ACC"] + 32, BYTES_END=names["BYTES"] + size, SIGNS_END=names["SIGNS"] + ecc(length) - 1, TEXT_END=names["BYTES"] + length,
                  WORDS_END=names["TONES"] + words, FULL=names["TONES"] + min(words, 4))
    assert at < 256
    text = FIRMWARE.format(words=32 * window, half=65536 - 256 * window, past=6 * size - 3, all=6 * size - 2, bytes=size, ecc=ecc(length), length=length).replace("        .data\n", "        .word 0\n" * (at - 1))
    for old, new in change:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    one = R.eng(1, 0) & 0xFF
    ports = dict(STATUS0=R.E_STATUS, RX0=R.E_RXFIFO, CTRL1=one, STATUS1=one + R.E_STATUS, TX1=one + R.E_TXFIFO)
    code, labels = basm(text, origin=0, consts={**names, **ports})
    assert len(code) <= 512, len(code)
    prog, wires = assemble(LOOK), [R.uio(i) for i in range(4)] + [R.uo(1)] * 4
    mouth, level = taught(1, lesson.words, wires)
    pins = [0] * 14
    for i in range(4):
        d = lesson.words[9] >> 4 * i & 7
        if d & 4:
            pins[(1, 2, 3, R.uo(1))[i]] = 0x10 | d
    engines = mouth + [(R.eng(1, R.E_PC), [level]), (R.BANK_BASE, prog.words),
                       (R.eng(0, R.E_START), [prog.start, prog.wrap_target << 8 | prog.wrap, 2500, 0,
                                              R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=False, rx_lsb=False, autopull=False, autopush=True), 0, R.lane_cfg({}),
                                              R.lane_in(R.uio(EAR))]),
                       (R.glob(R.G_PINSEL), pins)]
    return code, engines, {**labels, **names}


class Chip(Board):
    """The chip with its program, a microphone on uio7 and a device that listens on uio1 to uio3"""

    def __init__(self, lesson, speed="normal", change=()):
        super().__init__(CHIP, TOP, uio_in=0, ena=1)
        code, engines, self.names = image(lesson, speed, change)
        self.lesson, self.out = lesson, []
        self.write(R.glob(R.G_CTRL), 0x210)
        self.write(0, code)
        for a, ws in engines:
            self.write(a, ws)
        self.write(R.glob(R.G_CTRL), 0x101)                     # both at once: how many looks come before the sound does not hang on the host's speed

    def pins(self):
        v, oe = self.sim.uio_out, self.sim.uio_oe
        return tuple(v >> i & 1 if oe >> i & 1 else None for i in (1, 2, 3))

    def look(self, _):
        now = self.pins()
        if not self.out or now != self.out[-1][1]:
            self.out.append((self.n * CLOCK_NS, now))

    def listen(self, looks):
        """The microphone's levels, 48,000 a second. What the chip puts on the device's wires is kept in `out`: [(ns, levels)]"""
        s, t0, last = self.sim, self.n, None
        for k, v in enumerate(looks.tolist()):
            if v != last:
                s.uio_in, last = v << EAR, v
            end = t0 + (k + 1) * 1250
            while self.n < end:
                self.n += s.quiet(end - self.n)
                self.look(s)

    def judge(self, bits):
        """Has the device got this message, and nothing else? None, or what is wrong"""
        p, wire = self.lesson.p, int(self.lesson.p.lanes > 1)
        before, waves = Socket.sent(self, self.out[0][0])
        if before[wire] != p.rest[wire]:
            return f"at rest {before}"
        if wire:                                                # a data wire beside a clock may rest where it likes
            waves[0].insert(0, (0.0, before[0]))
            waves[2].insert(0, (0.0, before[2]))
        return p.judge(bits, *waves)
