"""Eight devices on one wire. None of them can hear, nobody gives them turns, their clocks differ, and still every message arrives.

Each chip listens to a device of its own, in whatever protocol it was taught (teach/), and shouts what the device says onto the common wire: open drain,
one pin, no input. Every message is shouted eight times. The pauses between the shouts differ from chip to chip, and they are chosen so that two chips
can spoil at most ONE of each other's eight shouts, whenever they begin and however their clocks drift within the limit. Seven others spoil seven, so one
comes through, always. `periods.py` finds such pauses and proves them. (The collision channel without feedback: Massey and Mathys, 1985.)

  sender      engine 0 shouts, engine 1 listens to the device, engine 2 notices its silence, the byte-engine makes the packets
  collector   engine 0 hears the wire and says where a packet begins and ends, the byte-engine keeps what is whole and new

A packet: 96 bits. 0xA, number of the chip (4 bits), number of the message (8), four words, checksum. A bit: the wire goes down, then the bit, then up."""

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

WIRE = 4                                        # pin uio4
CELL, BITS = 10, 96                             # clocks; a bit is four cells: down, the bit, up, up
COPIES = 8

SHOUT = """
.wrap_target
        wait txavail
        ld   x 95
bit:    set  l0=0
        out  l0 tsr
        set  l0=1
        jmp  x-- bit
        ld   y {outer}
rest:   ld   x {inner}
in_:    jmp  x-- in_
        jmp  y-- rest
        nop  [{more}]
.wrap
"""
HEAR = """
first:  wait fall l0
bit:    nop  [7]
        nop  [6]
        in   l0
        wait high l0
        ld   x 32                               ; no edge for two bits: the packet is over
quiet:  jmp  !pin l0 bit
        jmp  x-- quiet
over:   clr  rx                                 ; (it begins here)
        ld   x 15
mark:   in   l0                                 ; sixteen looks at the quiet wire are the mark between packets
        jmp  x-- mark
        jmp  first
"""

SENDER = """
        b    main
SEQ:    .word 0
LEFT:   .word 0
READY:  .word 0
PACK:   .word 0*5
TOTAL:  .word 0
NEXT:   .word 0*4
WAIT:   .word 0*4
main:   li   r1, 0x8408
        out  r1, POLY
        li   r1, 0x42F
        out  r1, CRC
        ldi  r4, 0                              ; r4: words of the device's message so far, r5: next word of the packet
        ldi  r5, 0
loop:   in   r1, STATUS1
        andi r1, 0x20
        beq  hush
        in   r1, RX1
        ldi  r2, NEXT
        add  r2, r4
        st   r1, [r2]
        addi r4, r4, 1
        cmpi r4, {count}
        bne  feed
        ldi  r2, NEXT                           ; a whole message: it waits until the one before has been shouted often enough
keep:   ld   r1, [r2]
        st   r1, [r2+4]
        addi r2, r2, 1
        addi r4, r4, -1
        bne  keep
        ldi  r1, 1
        st   r1, [r0+READY]
{again}        b    feed
hush:   in   r1, BITS1                          ; a message that is not finished?
        andi r1, 31
        or   r1, r4
        beq  feed
        in   r1, LANES2                         ; and silence (teach/silence.py; asked second, or the first bit of a new one would be taken for old)
        beq  feed
        ldi  r4, 0
        ldi  r1, 2
        out  r1, CTRL1
feed:   in   r1, STATUS0
        andi r1, 0x40
        bne  loop
        cmpi r5, 0
        bne  push
        ld   r1, [r0+LEFT]
        cmpi r1, 0
        bne  same
        ld   r1, [r0+READY]
        cmpi r1, 0
        bne  new
        ld   r1, [r0+PACK]                      ; nothing new: say the old one again, if there is one
        cmpi r1, 0
        beq  loop
        b    push
new:    st   r0, [r0+READY]
        ld   r1, [r0+SEQ]
        addi r1, r1, 1
        andi r1, 255
        st   r1, [r0+SEQ]
        li   r2, {head}
        or   r1, r2
        st   r1, [r0+PACK]
        li   r2, 0x6363
        out  r2, VALUE
        ldi  r3, PACK
sum:    ld   r1, [r3]
        out  r1, FEED
        shri r1, 8
        nop
        out  r1, FEED
        addi r3, r3, 1
        cmpi r3, TOTAL
        beq  last
        ld   r1, [r3+9]                         ; WAIT is nine places behind the packet's words
        st   r1, [r3]
        b    sum
last:   nop
        nop
        in   r1, VALUE
        st   r1, [r3]
        ldi  r1, {copies}
same:   addi r1, r1, -1
        st   r1, [r0+LEFT]
push:   ldi  r2, PACK
        add  r2, r5
        ld   r1, [r2]
        out  r1, TX0
        addi r5, r5, 1
        cmpi r5, 6
        bne  loop
        ldi  r5, 0
        b    loop
"""
AGAIN = """        out  r0, CTRL1                          ; the listener begins anew
        in   r1, RX1
        in   r1, RX1
        in   r1, RX1
        in   r1, RX1
        ldi  r1, 1
        out  r1, CTRL1
"""
COLLECTOR = """
        b    main
LAST:   .word 0*16
HEARD:  .word 0*16
SAID:   .word 0*64
RING:   .word 0*8
main:   li   r1, 0x8408
        out  r1, POLY
        li   r1, 0x42F
        out  r1, CRC
        ldi  r5, 0
word:   in   r1, STATUS0
        andi r1, 0x20
        beq  word
        in   r1, RX0
        ldi  r2, RING
        add  r2, r5
        st   r1, [r2]
        addi r5, r5, 1
        andi r5, 7
        addi r1, r1, 1
        bne  word
        ldi  r2, RING                           ; a mark. Seven words ago there must have been another one
        add  r2, r5
        ld   r1, [r2]
        addi r1, r1, 1
        bne  word
        li   r1, 0x6363
        out  r1, VALUE
        mov  r3, r5
        ldi  r4, 6
sum:    addi r3, r3, 1
        andi r3, 7
        ldi  r2, RING
        add  r2, r3
        ld   r1, [r2]
        out  r1, FEED
        shri r1, 8
        nop
        out  r1, FEED
        addi r4, r4, -1
        bne  sum
        nop
        nop
        in   r1, VALUE
        cmpi r1, 0
        bne  word
        mov  r3, r5
        addi r3, r3, 1
        andi r3, 7
        ldi  r2, RING
        add  r2, r3
        ld   r6, [r2]                           ; r6: the first word
        mov  r1, r6
        shri r1, 12
        cmpi r1, 10
        bne  word
        mov  r4, r6
        shri r4, 8
        andi r4, 15                             ; r4: who
        ldi  r2, HEARD
        add  r2, r4
        ld   r1, [r2]
        addi r1, r1, 1
        st   r1, [r2]
        ldi  r2, LAST
        add  r2, r4
        ld   r1, [r2]
        sub  r1, r6
        beq  word                               ; known already
        mov  r7, r4
        shli r7, 2
        ldi  r1, SAID
        add  r7, r1
        ldi  r4, 4
copy:   addi r3, r3, 1
        andi r3, 7
        ldi  r1, RING
        add  r1, r3
        ld   r1, [r1]
        st   r1, [r7]
        addi r7, r7, 1
        addi r4, r4, -1
        bne  copy
        st   r6, [r2]                           ; last of all, so that the host never takes half a message
        b    word
"""
PORTS = dict(STATUS0=R.E_STATUS, RX0=R.E_RXFIFO, TX0=R.E_TXFIFO, CTRL1=R.eng(1, 0) & 0xFF, STATUS1=R.eng(1, R.E_STATUS) & 0xFF,
             RX1=R.eng(1, R.E_RXFIFO) & 0xFF, BITS1=R.eng(1, 0x18) & 0xFF, LANES2=R.eng(2, 0x19) & 0xFF, CRC=R.CRC0, POLY=R.CRC0 + 1, VALUE=R.CRC0 + 5, FEED=R.CRC0 + 7)


def build(text, **k):
    """`.word 0*n` is n words"""
    text = re.sub(r"\.word 0\*(\d+)", lambda m: "\n        ".join([".word 0"] * int(m[1])), text.format(**k) if k else text)
    return byteasm(text, origin=0, consts=PORTS)


def crc(words):
    """CRC_A of the words, low byte first"""
    c = 0x6363
    for b in (x for w in words for x in (w & 255, w >> 8)):
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ (0x8408 if c & 1 else 0)
    return c


def packet(who, number, words):
    ws = [0xA000 | who << 8 | number & 255, *words, *[0] * (4 - len(words))]
    return ws + [crc(ws)]


def pause(period):
    """(outer, inner, more) of the engine's waiting loops for a period that is as long as asked or a little longer, and the period in clocks"""
    want = -(-period // CELL) - 1 - 4 * BITS - 1           # ticks for: y, rounds of (x, inner + 1 times, jmp), nop and what it waits
    best = None
    for inner in range(20, 256):
        rounds = max(1, (want - 1) // (inner + 3))
        for r in (rounds, rounds + 1):
            for more in range(8):
                ticks = r * (inner + 3) + 1 + more
                if r <= 256 and ticks >= want and (best is None or ticks < best[0]):
                    best = ticks, r - 1, inner, more
    ticks, outer, inner, more = best
    return (outer, inner, more), (ticks - want) * CELL + -(-period // CELL) * CELL


class Sender(Board):
    def __init__(self, who, period, lesson, copies=COPIES, chip=CHIP, change=()):
        super().__init__(chip, TOP, uio_in=1 << WIRE, ena=1)
        self.lesson = lesson
        (outer, inner, more), self.period = pause(period)
        self.write(R.glob(R.G_CTRL), 0x210)
        text = SENDER
        for old, new in change:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        code, self.names = build(text, count=lesson.p.count, head=0xA000 | who << 8, copies=copies, again=AGAIN if lesson.listen else "")
        assert self.names["PACK"] == 4 and self.names["WAIT"] == 4 + 1 + 9
        self.write(0, code)
        self.setup_engine(0, bitasm(SHOUT.format(outer=outer, inner=inner, more=more)), div=CELL, shift=R.shift_cfg(tx_bits=0, tx_lsb=False),
                          lanecfg=R.lane_cfg({0: {"od"}}))
        self.write(R.eng(0, R.E_PC), [1])
        self.write(R.glob(R.G_PINSEL + WIRE), [R.pinsel(0, 0)])
        self.wire(lesson.p.rest)
        ear, level = taught(1, lesson.words, [R.uio(0), R.uio(1), R.uio(2), 31, 31, 31, 31, 31])
        for a, ws in [*ear, (R.eng(1, R.E_PC), [level])]:
            self.write(a, ws)
        self.write(R.eng(1, 0), [1])
        watch(self, 2, lesson.p, [R.uio(i) for i in range(3)])
        self.write(R.eng(2, 0), [1])
        self.write(R.glob(R.G_CTRL), 0x101)
        self.clock(100)

    def wire(self, v):
        self.sim.uio_in = self.sim.uio_in & ~7 | v[0] | v[1] << 1 | v[2] << 2

    def run(self, plan, clocks):
        """The device does `plan` [(clock from now, levels)] -> [(clock, does the chip pull the wire down)] from now on"""
        s, start, pin = self.sim, self.n, 1 << WIRE
        plan, out = list(plan), [(0, bool(s.uio_oe & pin))]                # (in its order: a shaking edge that is overtaken comes with the next)
        while self.n - start < clocks:
            while plan and plan[0][0] <= self.n - start:
                self.wire(plan.pop(0)[1])
            self.clock()
            assert not s.uio_oe & s.uio_out & pin       # never pushes the wire up
            down = bool(s.uio_oe & pin)
            if down != out[-1][1]:
                out.append((self.n - start, down))
        return out


class Collector(Board):
    def __init__(self, chip=CHIP):
        super().__init__(chip, TOP, uio_in=1 << WIRE, ena=1)
        self.write(R.glob(R.G_CTRL), 0x210)
        code, self.names = build(COLLECTOR)
        self.write(0, code)
        self.setup_engine(0, bitasm(HEAR), div=1, shift=R.shift_cfg(rx_bits=0, rx_lsb=False), lanein0=R.lane_in(R.uio(WIRE), 31))
        self.write(R.eng(0, R.E_START), [bitasm(HEAR).labels["over"]])
        self.write(R.glob(R.G_CTRL), 0x101)
        self.clock(100)
        self.known, self.plan = [0] * 16, []
        self.every_clock.append(self.follow)

    def follow(self, s):
        """After every clock, also while the host reads: the wire goes on"""
        while self.plan and self.plan[-1][0] <= self.n:
            s.uio_in = s.uio_in & ~(1 << WIRE) | self.plan.pop()[1] << WIRE

    def play(self, edges, until=0):
        """`edges`: [(clock, level)] of the wire from now on"""
        self.plan = [*edges[::-1], *self.plan]
        self.clock(max(0, until - self.n))

    def news(self):
        """What the host finds that it has not seen: [(who, number, four words)]"""
        out = []
        last = self.read(self.names["LAST"], 16)
        for who, (a, b) in enumerate(zip(last, self.known)):
            if a != b:
                out.append((who, a & 255, self.read(self.names["SAID"] + 4 * who, 4)))
        self.known = last
        return out
