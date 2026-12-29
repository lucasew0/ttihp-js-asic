"""The chip knows how long its cable is, and at which metre it was cut, from its ordinary messages.

A wire answers: what goes in at one end comes back from the other after the time that it takes there and back, 10 ns a metre. With a resistor at the
chip that is larger than the wire's own (200 ohm for a wire of 100) the near end only rises to a third of the way at first. It crosses the middle
when the answer of an open end arrives. One more pin, on the wire's side of that resistor, sees the moment.

  engine 1     speaks the protocol, any protocol, exactly as before
  engine 0     waits until the wire has been quiet for three microseconds, so that all old echoes are gone; when the next message begins, it looks at the second pin at every clock
  byte-engine  finds the first look at which the pin had followed. That is the length of the cable in clocks (16.7 ns, 1.7 m). Two messages in a row that
               agree count; if they say something new, the host gets a word

The device at the other end sees nothing of it: nothing is sent that wouldn't be sent anyway."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach")]

from plug import Loaded, R  # noqa: E402  (first: it sets the paths)
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

SENSE, LOOKS, WORDS = R.uio(7), 15, 4
EAR = f"""
again: ld x 31
one:   jmp pin l0 again
       jmp x-- one
       ld x 31
two:   jmp pin l0 again
       jmp x-- two
       ld x 31
three: jmp pin l0 again
       jmp x-- three
       wait rise l0
       ld x {WORDS - 1}
b:     {"; ".join(["in l1"] * LOOKS)}
       jmp x-- b
       halt
""".replace("; ", "\n")
NONE = WORDS * 16                       # no answer in the time
CLOCK_METRES = 1e3 / 60 / 10             # there and back, at 5 ns a metre

FIRMWARE = """
        jal  r7, main
SPAN:   .word 0x7FFF
LAST:   .word 0x7FFF
LEAST:  .word {none}
LEFT:   .word 8
main:   out  r0, CTRL0                  ; once more: the engine halts after every message, so that no word can be lost
        ldi  r1, 1
        out  r1, CTRL0
        ldi  r5, 1                      ; r5: looks of this message, from 1 on, r6: words
        ldi  r6, {words}
        ldi  r4, {none}
word:   in   r1, STATUS0
        andi r1, 0x20
        beq  word
        in   r1, RX0
        cmpi r4, {none}
        bne  have                       ; the answer was in an earlier word
        cmpi r1, 0
        beq  have
        mov  r4, r5
first:  mov  r2, r1                     ; the first look is the lowest bit
        andi r2, 1
        bne  have
        addi r4, r4, 1
        shri r1, 1
        b    first
have:   addi r5, r5, 16
        addi r6, r6, -1
        bne  word
; an answer can come too late (the echo of a short pulse alone is too weak, it needs the next one's help) but never too early
        ld   r1, [r0+LAST]
        st   r4, [r0+LAST]
        ld   r2, [r0+LEAST]
        call less
        beq  keep
        st   r4, [r0+LEAST]
keep:   ld   r2, [r0+SPAN]              ; shorter than ever, and twice the same, give or take one: cut
        addi r2, r2, -1
        call less
        beq  count
        call near
        bcc  count
        b    say
count:  ld   r1, [r0+LEFT]              ; or the least of eight messages is something else, and the last one agrees
        addi r1, r1, -1
        st   r1, [r0+LEFT]
        bne  main
        ld   r4, [r0+LEAST]
        ld   r1, [r0+LAST]
        call near
        bcc  again
        ld   r1, [r0+SPAN]
        call near
        bcs  again
say:    st   r4, [r0+SPAN]
        out  r4, BOX
again:  ldi  r1, 8
        st   r1, [r0+LEFT]
        ldi  r1, {none}
        st   r1, [r0+LEAST]
        b    main
near:   sub  r1, r4                     ; C if r1 and r4 differ by one at most
        addi r1, r1, 1
        cmpi r1, 3
        ret
less:   ldi  r3, 1                      ; Z unless r4 < r2
        sub  r2, r4
        beq  back
        bcc  is
        ldi  r3, 0
is:     cmpi r3, 0
back:   ret
"""


def image():
    text = FIRMWARE.format(words=WORDS, none=NONE)
    code, labels = basm(text, origin=0, consts=dict(CTRL0=R.eng(0, 0) & 0xFF, STATUS0=R.E_STATUS, RX0=R.E_RXFIFO, BOX=R.MBOX & 0xFF))
    return code, labels


class Cable:
    """A wire of 100 ohm behind `source` ohm, open at the other end (a chip's input takes no current), cut or shorted. No losses but `loss` a pass.
    Every edge that goes in gives a series of steps at both ends"""

    def __init__(self, metres, source=200.0, end=1.0, loss=0.98, z=100.0, ns=5.0, limits=(0.5, 0.5), noise=0.0, seed=0):
        self.go, self.back = z / (z + source), (source - z) / (source + z)
        self.metres, self.source, self.end, self.loss, self.ns, self.limits = metres, source, end, loss, ns, limits
        self.noise, self.r = noise, random.Random(seed)
        self.steps, self.far, self.level, self.seen, self.heard = [], [], 0.0, 0, []

    def edge(self, t, up):
        one, a = 2 * self.metres * self.ns, (1 if up else -1) * self.go
        self.steps.append((t, a))
        for k in range(40):
            a *= self.loss
            self.far.append((t + (k + 0.5) * one, a * (1 + self.end)))
            a *= self.end * self.loss
            self.steps.append((t + (k + 1) * one, a * (1 + self.back)))
            a *= self.back
            if abs(a) < 1e-3:
                break
        self.steps.sort()

    def at(self, t):
        """What a pin at the near end sees"""
        while self.steps and self.steps[0][0] <= t:
            self.level += self.steps.pop(0)[1]
        level = self.level + (self.r.gauss(0, self.noise) if self.noise else 0)
        self.seen = 1 if level > self.limits[1] else 0 if level < self.limits[0] else self.seen
        return self.seen


class Speaker(Loaded):
    """The chip speaks a protocol that a host has loaded, through a cable, and measures it"""

    def __init__(self, lesson, cable):
        self.lesson, self.cable, self.pin, self.drive = lesson, cable, 2 if lesson.p.lanes > 1 else 1, None
        super().__init__()
        idle = lesson.p.idle
        if idle:
            cable.level = cable.seen = 1
        code, self.names = image()
        self.write(R.SRAM_BASE, code)
        ear = {i: {"inv_in"} if idle else {} for i in range(2)}
        self.setup_engine(0, assemble(EAR), div=1, shift=R.shift_cfg(tx_bits=0, rx_bits=LOOKS, tx_lsb=True, rx_lsb=True, autopull=False, autopush=True),
                          lanecfg=R.lane_cfg(ear), lanein0=R.lane_in(R.uio(self.pin), SENSE))
        self.write(R.glob(R.G_CTRL), 0x500)

    def wires(self, s):
        super().wires(s)
        up = s.uio_out >> self.pin & 1 if s.uio_oe >> self.pin & 1 else self.drive
        if up is not None and up != self.drive:
            if self.drive is not None:
                self.cable.edge(self.ns, up)
            else:
                self.cable.level = self.cable.seen = up
            self.drive = up
        s.uio_in = s.uio_in & ~(0x80 | 1 << self.pin) | (up or 0) << self.pin | self.cable.at(self.ns) << 7


if __name__ == "__main__":
    print(len(image()[0]), "words,", len(assemble(EAR).words), "in engine 0")
