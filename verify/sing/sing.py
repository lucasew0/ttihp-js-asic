"""The chip tells a phone what it has heard.

A chip that listens to a device needs a computer beside it to say what the device said. Here a small speaker on one pin is enough: the byte-engine turns
what a bit-engine has heard into text, adds the redundancy, and sings it in the format of ggwave, which free apps and a web page understand on any phone.

  engine 0   shifts the sound out: 64 steps to a sample, 37,500 samples a second. How many of the 64 are high is the sound's level (a capacitor and the
             speaker itself smooth it)
  engine 1   listens to the device, in whatever protocol it was given
  engine 2   notices when the device is silent, so that a message that was broken off is forgotten (teach/silence.py)
  byte-engine  adds up to 16 tones for each sample, from a table of 64 sines; between two samples it looks whether engine 1 has heard anything new.
             Before a message it works out ggwave's Reed-Solomon code

The format is ggwave's (Georgi Gerganov, MIT licence), read from its source; no code is taken from it. Six tones at a time, each one of 16, are three bytes;
16 tones mark the beginning and 16 others the end."""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach", "../kin")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import CLOCK_NS, Board, R  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from kin import taught  # noqa: E402
from silence import watch  # noqa: E402

DIV, STEPS = 25, 64
FRAME = 800                                                     # samples in a frame of ggwave: 37,500 a second
LOUD = 1322                                                     # of one tone, in 1/256 steps
WORDS = 8                                                       # most words in one message
SOUND = ".wrap_target\nout l0 tsr\n.wrap\n"
VARS = "HEAD TAIL LEFT QUIET N SHIFT FROM CHUNKS COUNT STEP LEN ECC AT END LINK".split()
SPEEDS = {"normal": 9, "fast": 6, "fastest": 3}                  # frames for three bytes. ggwave tries `normal` first and misreads it least

FIRMWARE = """
        jal  r7, main
        .data
main:   st   r0, [r0+HEAD]
        st   r0, [r0+TAIL]
        ldi  r1, {count}
        st   r1, [r0+LEFT]
quiet:  st   r0, [r0+QUIET]
idle:   jal  r6, ear
        ld   r1, [r0+HEAD]
        ld   r2, [r0+TAIL]
        sub  r1, r2
        beq  idle
        cmpi r1, {words}
        bcc  many
        ld   r1, [r0+QUIET]
        addi r1, r1, 1
        st   r1, [r0+QUIET]
        shri r1, 9
        beq  idle
        b    text
many:   ldi  r1, {words}
        add  r1, r2
        st   r1, [r0+AT]
        b    take
text:   ld   r1, [r0+HEAD]
        st   r1, [r0+AT]
; the words as text: four hexadecimal digits each
take:   ldi  r5, TEXT
digits: jal  r6, ear
        ld   r1, [r0+TAIL]
        ld   r2, [r0+AT]
        sub  r2, r1
        beq  coded
        addi r2, r1, 1
        st   r2, [r0+TAIL]
        andi r1, 15
        ldi  r2, RING
        add  r2, r1
        ld   r3, [r2]
        ldi  r4, 4
digit:  mov  r1, r3
        shri r1, 12
        cmpi r1, 10
        bcs  under
        addi r1, r1, 7
under:  ldi  r2, 48
        add  r1, r2
        st   r1, [r5]
        addi r5, r5, 1
        shli r3, 4
        addi r4, r4, -1
        bne  digit
        b    digits

; Reed-Solomon over GF(256): first the generator, then the remainder
coded:  st   r5, [r0+END]
        ldi  r1, TEXT
        sub  r5, r1
        st   r5, [r0+LEN]
        shri r5, 2
        ldi  r1, LONG
        add  r1, r5
        ld   r1, [r1]
        st   r1, [r0+ECC]
        ldi  r5, GEN
        ldi  r1, 1
        st   r1, [r5]
        ldi  r2, 13
        ldi  r3, REST
clear:  st   r0, [r5+1]
        st   r0, [r3]
        addi r5, r5, 1
        addi r3, r3, 1
        addi r2, r2, -1
        bne  clear
        ldi  r1, 1
        st   r1, [r0+N]                 ; the root
        st   r0, [r0+COUNT]
root:   ld   r5, [r0+COUNT]
        ldi  r1, GEN
        add  r5, r1
term:   jal  r6, ear
        ld   r1, [r5]
        ld   r2, [r0+N]
        call mul
        ld   r1, [r5+1]
        xor  r1, r3
        st   r1, [r5+1]
        addi r5, r5, -1
        ldi  r1, BEFORE
        sub  r1, r5
        bne  term
        ld   r1, [r0+N]
        ldi  r2, 2
        call mul
        st   r3, [r0+N]
        ld   r1, [r0+COUNT]
        addi r1, r1, 1
        st   r1, [r0+COUNT]
        ld   r2, [r0+ECC]
        sub  r2, r1
        bne  root
        ldi  r5, TEXT
byte:   st   r5, [r0+FROM]
        ld   r1, [r5]
        ldi  r5, REST
        ld   r2, [r5]
        xor  r1, r2
        st   r1, [r0+N]
        ld   r1, [r0+ECC]
        st   r1, [r0+COUNT]
over:   jal  r6, ear
        ld   r1, [r0+N]
        ld   r2, [r5+NEXT]
        call mul
        ld   r1, [r5+1]
        xor  r1, r3
        st   r1, [r5]
        addi r5, r5, 1
        ld   r1, [r0+COUNT]
        addi r1, r1, -1
        st   r1, [r0+COUNT]
        bne  over
        ld   r5, [r0+FROM]
        addi r5, r5, 1
        ld   r1, [r0+END]
        sub  r1, r5
        bne  byte
        ld   r2, [r0+ECC]
        ldi  r3, REST
tail:   ld   r1, [r3]
        st   r1, [r5]
        addi r3, r3, 1
        addi r5, r5, 1
        addi r2, r2, -1
        bne  tail
        st   r0, [r5]
        st   r0, [r5+1]
        jal  r6, ear
        ldi  r1, THIRDS                 ; how many times three bytes
        sub  r5, r1
        ldi  r4, 0
        ldi  r2, 3
third:  addi r4, r4, 1
        sub  r5, r2
        cmpi r5, 3
        bcc  third
        st   r4, [r0+CHUNKS]
        ldi  r5, MSG
        st   r5, [r0+FROM]
        ld   r1, [r0+LEN]               ; and the length has a code of its own: three times and twice as much
        st   r1, [r5]
        mov  r2, r1
        shli r2, 1
        st   r2, [r5+2]
        xor  r2, r1
        st   r2, [r5+1]

; ------------------------------------------------------------------------------------------ the sound
        ldi  r1, 0
        st   r1, [r0+STEP]
        call mark
sample: ldi  r3, PHASE
        ld   r4, [r0+N]
        ldi  r6, SINE
        ldi  r5, 0
tone:   ld   r1, [r3]
        ld   r2, [r3+16]
        add  r1, r2
        st   r1, [r3]
        shri r1, 10
        add  r1, r6
        ld   r1, [r1]
        add  r5, r1
        addi r3, r3, 1
        addi r4, r4, -1
        bne  tone
        ld   r1, [r0+SHIFT]
        shr  r5, r1
        shri r5, 8
        ldi  r4, 4
        ldi  r3, 16
        b    put
spare:  jal  r6, ear                    ; (the queue is full, so there is time for the longer question)
put:    jal  r6, poll
        in   r1, STATUS0
        andi r1, 0x40
        bne  spare
        li   r2, 0xFFFF
        cmpi r5, 16
        bcc  full
        mov  r1, r3
        sub  r1, r5
        shl  r2, r1
        cmpi r5, 0
        bne  some
        ldi  r2, 0
some:   mov  r5, r3
full:   out  r2, TX0
        sub  r5, r3
        addi r4, r4, -1
        bne  put
        ld   r1, [r0+COUNT]
        addi r1, r1, -1
        st   r1, [r0+COUNT]
        bne  sample
; the next tones: 0 the beginning, then the bytes, then the end
        ld   r1, [r0+CHUNKS]
        addi r1, r1, -1
        st   r1, [r0+CHUNKS]
        bmi  last
        ld   r4, [r0+FROM]
        ldi  r5, 0
three:  ld   r1, [r4]
        andi r1, 15
        call pitch
        ld   r1, [r4]
        shri r1, 4
        call pitch
        addi r4, r4, 1
        cmpi r5, 6
        bne  three
        st   r4, [r0+FROM]
        st   r5, [r0+N]
        st   r0, [r0+SHIFT]
        li   r1, {chunk}
        st   r1, [r0+COUNT]
        b    sample
last:   addi r1, r1, 1
        bne  over_
        ldi  r1, 1
        st   r1, [r0+STEP]
        call mark
        b    sample
over_:  jal  r7, quiet

; tone r1 of the r5-th group of 16: how far its phase goes in a sample
pitch:  mov  r2, r5
        shli r2, 4
        add  r1, r2
high:   ldi  r2, 40
        add  r1, r2
        mov  r3, r1                     ; 81.92 times: 82 less 20/256
        shli r3, 4
        mov  r2, r3
        shli r2, 2
        add  r2, r3
        shli r1, 1
        add  r2, r1
        shli r1, 1
        add  r1, r3
        shri r1, 8
        sub  r2, r1
        ldi  r3, PACE
        add  r3, r5
        st   r2, [r3]
        addi r5, r5, 1
        ret
; 16 tones: every even one of 32 or its neighbour above, by turns
mark:   st   r7, [r0+LINK]
        ldi  r5, 0
marks:  jal  r6, poll
        mov  r1, r5
        ld   r2, [r0+STEP]
        add  r1, r2
        andi r1, 1
        add  r1, r5
        add  r1, r5
        call high
        cmpi r5, 16
        bne  marks
        st   r5, [r0+N]
        ldi  r1, 2
        st   r1, [r0+SHIFT]
        li   r1, 12800
        st   r1, [r0+COUNT]
        ld   r7, [r0+LINK]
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
        beq  small
        li   r4, 0x11D
        xor  r1, r4
small:  shri r2, 1
        b    bits
back:   ret
; has engine 1 heard anything? Then all that waits is taken (soon/: a device that speaks again soon must not find the queue full or the listener stopped)
poll:   in   r1, STATUS1
        andi r1, 0x20
        beq  none
heard:
        ld   r1, [r0+HEAD]
        addi r2, r1, 1
        st   r2, [r0+HEAD]
        st   r0, [r0+QUIET]
        andi r1, 15
        ldi  r2, RING
        add  r2, r1
        in   r1, RX1
        st   r1, [r2]
{again}none:   jr   r6
; the same, and is something unfinished? (While the sound is made this is asked only when its queue is full, or there would be no time)
ear:    in   r1, STATUS1
        andi r1, 0x20
        bne  heard
        in   r1, BITS1                  ; a message that is not finished?
        andi r1, 31
{unfinished}part:   in   r1, LANES2                 ; and silence (teach/silence.py; asked second, or the first bit of a new one would be taken for old)
        beq  none
first:
{first}        ldi  r1, 2
        out  r1, CTRL1
{empty}        jr   r6
"""
WORDS_TOO = """        bne  part
        ld   r1, [r0+LEFT]
        cmpi r1, {count}
        beq  none
""", """        ldi  r1, {count}
        st   r1, [r0+LEFT]
""", """        in   r1, RX1                    ; (and forgets what it took for a message in the silence)
        in   r1, RX1
        in   r1, RX1
        in   r1, RX1
"""
AGAIN = """        ld   r1, [r0+LEFT]
        addi r1, r1, -1
        st   r1, [r0+LEFT]
        bne  poll
        b    first                      ; the listener begins anew
"""
COUNTED = """        ld   r1, [r0+LEFT]
        addi r1, r1, -1
        st   r1, [r0+LEFT]
        bne  poll
        ldi  r1, {count}
        st   r1, [r0+LEFT]
"""


def ecc(n):
    """Bytes of redundancy for n bytes"""
    return 2 if n < 4 else max(4, 2 * (n // 5))


def image(lesson, speed="normal", change=()):
    """(SRAM, [(address, words)] for the engines, names). `lesson`: what engine 1 has to be, see teach/lesson.py"""
    sine = [round(LOUD * (1 + math.sin(2 * math.pi * i / 64))) for i in range(64)]
    # (what is worked out before a message may lie where the tones' paces are, and the remainder just behind the longest text)
    names, at, data = {n: 1 + i for i, n in enumerate(VARS)}, 1 + len(VARS), [0] * len(VARS)
    for name, ws in (("RING", [0] * 16), ("ECCS", [ecc(4 * n) for n in range(1, WORDS + 1)]), ("SINE", sine), ("MSG", [0] * 50),
                     ("PHASE", [(i * i << 11) & 0xFFFF for i in range(16)]), ("PACE", [0] * 16)):
        names[name], at, data = at, at + len(ws), data + ws
    names |= dict(TEXT=names["MSG"] + 3, THIRDS=names["MSG"] - 2, REST=names["MSG"] + 36, LONG=names["ECCS"] - 1, GEN=names["PACE"], BEFORE=names["PACE"] - 1)
    names["NEXT"] = names["GEN"] + 1 - names["REST"]           # (at most 31, so that it fits into an instruction)
    assert at < 256
    # The listener that counts the bits of a whole message must not be started anew after each, but its words count
    parts = (AGAIN if lesson.listen else COUNTED, *WORDS_TOO[:2], WORDS_TOO[2] if lesson.listen else "")
    again, unfinished, first, empty = (x.format(count=lesson.p.count) for x in parts)
    text = FIRMWARE.format(count=lesson.p.count, words=WORDS, chunk=SPEEDS[speed] * FRAME, again=again, unfinished=unfinished, first=first, empty=empty)
    text = text.replace("        .data\n", "".join(f"        .word {w}\n" for w in data))
    for old, new in change:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    ports = dict(STATUS0=R.E_STATUS, TX0=R.E_TXFIFO, CTRL1=R.eng(1, 0) & 0xFF, STATUS1=(R.eng(1, 0) & 0xFF) + R.E_STATUS, RX1=(R.eng(1, 0) & 0xFF) + R.E_RXFIFO,
                 BITS1=R.eng(1, 0x18) & 0xFF, LANES2=R.eng(2, 0x19) & 0xFF)
    code, labels = basm(text, origin=0, consts={**names, **ports})
    assert len(code) <= 512, len(code)

    prog, silent = assemble(SOUND), [R.uio(0), R.uio(1), R.uio(2), 31, 31, 31, 31, 31]
    ear, level = taught(1, lesson.words, silent)
    engines = ear + [(R.eng(1, R.E_PC), [level]), (R.BANK_BASE, prog.words),
                     (R.eng(0, R.E_START), [prog.start, prog.wrap_target << 8 | prog.wrap, DIV, 0,
                                            R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=False, rx_lsb=False, autopull=True, autopush=False), 0, R.lane_cfg({0: {"oe"}})]),
                     (R.eng(0, R.E_PC), [0]), (R.glob(R.G_PINSEL), [0] * PIN + [R.pinsel(0, 0)] + [0] * 6)]
    return code, engines, {**labels, **names}


PIN = 7                             # uio7: the speaker


class Singer(Board):
    """The chip with its program, a device on uio0 to uio2 and a speaker on uio7"""

    def __init__(self, lesson, speed="normal", change=()):
        super().__init__(CHIP, TOP, uio_in=0, ena=1)
        code, engines, self.names = image(lesson, speed, change)
        self.lesson, self.sound = lesson, []
        self.wire(lesson.p.rest)
        self.write(R.glob(R.G_CTRL), 0x210)
        self.write(0, code)
        for a, ws in engines:
            self.write(a, ws)
        self.write(R.eng(0, 0), [1])
        self.write(R.eng(1, 0), [1])
        watch(self, 2, lesson.p, [R.uio(i) for i in range(3)])
        self.write(R.eng(2, 0), [1])
        self.write(R.glob(R.G_CTRL), 0x100)
        self.clock(200)

    def wire(self, v):
        self.sim.uio_in = v[0] | v[1] << 1 | v[2] << 2

    def run(self, clocks, plan=()):
        """`plan`: [(clock from now, levels)] of the device. The clocks at which the speaker's pin changes are kept in `sound`"""
        s, end, plan = self.sim, self.n + clocks, [(self.n + t, v) for t, v in plan]
        pin = s.uio_out >> PIN & 1
        while self.n < end:
            while plan and plan[0][0] <= self.n:
                self.wire(plan.pop(0)[1])
            self.n += s.quiet((min(end, plan[0][0]) if plan else end) - self.n)
            now = s.uio_out >> PIN & 1
            if now != pin:
                self.sound.append(self.n)
                pin = now

    def device(self, messages, r, pause=20e-6):
        """What the device puts on the wires for these messages, in clocks"""
        p, out, t = self.lesson.p, [], 100
        for bits in messages:
            begin = r.random()                                          # it knows nothing of our clock
            wave = [(t + max(0, math.ceil(x / CLOCK_NS + begin)), v) for x, v in p.wave(bits, r)]
            t = wave[-1][0] + round((3 * p.period / CLOCK_NS) + pause * 60e6)
            out += wave
        return out, t


# ---------------------------------------------------------------------------------------------- the same in numbers, for studies
def product(a, b):
    out = 0
    while b:
        out ^= a * (b & 1)
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return out


def redundancy(data, n):
    gen, root = [1], 1
    for _ in range(n):
        gen = [a ^ b for a, b in zip([*gen, 0], [0, *(product(g, root) for g in gen)])]
        root = product(root, 2)
    rest = [0] * n
    for d in data:
        f = d ^ rest[0]
        rest = [a ^ product(f, g) for a, g in zip([*rest[1:], 0], gen[1:])]
    return rest


def tones(data, speed="fastest"):
    """[(tones, frames)] of a message, tone 0 at 1875 Hz"""
    s = [len(data), *redundancy([len(data)], 2), *data, *redundancy(data, ecc(len(data)))]
    s += [0] * (-len(s) % 3)
    out = [[32 * (j % 3) + 16 * k + (b >> 4 * k & 15) for j, b in enumerate(s[i:i + 3]) for k in (0, 1)] for i in range(0, len(s), 3)]
    return [([2 * i + i % 2 for i in range(16)], 16), *((t, SPEEDS[speed]) for t in out), ([2 * i + 1 - i % 2 for i in range(16)], 16)]


def levels(data, speed="fastest", phases=None):
    """How many of the 64 steps are high, sample by sample, as the byte-engine works it out. `phases`: of the 16 tones, changed"""
    import numpy as np
    phases = np.array([(i * i << 11) & 0xFFFF for i in range(16)]) if phases is None else phases
    sine, out = np.array([round(LOUD * (1 + math.sin(2 * math.pi * i / 64))) for i in range(64)]), []
    for bins, frames in tones(data, speed):
        n = np.array(bins) + 40
        pace, t = 82 * n - (20 * n >> 8), np.arange(1, frames * FRAME + 1)
        k = len(n)
        phase = (phases[:k, None] + pace[:, None] * t) & 0xFFFF
        phases[:k] = phase[:, -1]
        out.append(sine[phase >> 10].sum(0) >> (10 if k == 16 else 8))
    return np.concatenate(out)


def edges(level, start=0):
    """The clocks at which the pin changes"""
    out, t = [], start
    for v in level.tolist():
        if v:
            if out and out[-1] == t:
                out.pop()
            else:
                out.append(t)
            out.append(t + v * DIV)
        t += STEPS * DIV
    return out
