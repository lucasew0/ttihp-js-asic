"""Learn a made-up SPI device by listening to it once, then answer in its place.

python standin/spi.py --mix LFG [--back] [--seeds N] [--first S] [--name seed-prefix]
The device: SPI mode 0 to 3, one command byte, 0 to 16 dummy clocks, 1 to 4 reply bytes, 12 commands. After the lesson the
real device is gone; the chip must answer 24 commands, some transfers in between are cut short, and MISO must be let go
between transfers. `--back`: engine 3 also sends words from memory without any gap, 8 clocks a bit.
Letters say what the chip under test (VERIFY_SRC) has: L learner (else firmware), F fetch ahead, G guards (else firmware
lets go of the pin, which takes engine 3), D feeder (else firmware feeds engine 3).
The time of half an SCK period shrinks until an answer is wrong."""

import argparse
import json
import multiprocessing
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../heldout"))
from bench import UIO, Bench, R, assemble, basm  # noqa: E402

HALVES = (400, 300, 200, 150, 120, 90, 70, 55, 45, 36, 30, 25, 21, 18, 15, 13, 11, 9, 8, 7, 6, 5, 4, 3)
SCK, CS, ONE, MOSI = 0, 1, 2, 3                 # ui pins; ONE is held high. MISO is uio0, the busy line uio1
RING, TRACE, CTX = 0xA0, 0x100, 0x90
B_BIT = 8                                       # clocks a bit on the busy line, unless asked otherwise
BUSY, STEADY = (16, 12, 10, 8, 7, 6, 5, 4, 3, 2, 1), 120


def draw(rng):
    cmds = rng.sample(range(256), 12)
    return dict(cpol=rng.getrandbits(1), cpha=rng.getrandbits(1), dummy=rng.choice((0, 4, 8, 16)),
                table={c: [rng.getrandbits(8) for _ in range(rng.randint(1, 4))] for c in cmds}, order=cmds,
                ring=[rng.getrandbits(16) for _ in range(32)])


# Bit-engine programs. l1 is SCK turned so that a rise is the sampling edge, l2 is CS, l3 a constant 1.
def programs(d, guard):
    skip = 8 + d["dummy"] - 1
    if guard:           # a guard on CS starts the program again, so it may wait for edges
        cmd = "top: wait low l2\n push\n in l3\n ld x 7\nb: wait rise l1\n in l0\n jmp x-- b\nh: jmp h"
        rep = f"top: wait low l2\n ld x {skip}\ns: wait rise l1\n jmp x-- s\n.wrap_target\n wait rise l1\n in l0\n.wrap"
        ans = f"top: jmp !txavail w\nd: out l0 tsr\n jmp txavail d\nw: jmp txavail d\n jmp pin l2 w\n ld x {skip}\ns: wait rise l1\n jmp x-- s\n.wrap_target\n wait fall l1\n out l0 tsr\n.wrap"
    else:               # every loop also looks at CS
        cmd = ("top: clr rx\nw: jmp pin l2 w\n push\n in l3\n ld x 7\nc: jmp pin l2 top\n jmp pin l1 c\nb: jmp pin l2 top\n jmp !pin l1 b\n in l0\n jmp x-- c\n"
               "h: jmp !pin l2 h\n jmp top")
        rep = (f"top: clr rx\nw: jmp pin l2 w\n ld x {skip}\nt: jmp pin l2 top\n jmp pin l1 t\ns: jmp pin l2 top\n jmp !pin l1 s\n jmp x-- t\n"
               "c: jmp pin l2 top\n jmp pin l1 c\nb: jmp pin l2 top\n jmp !pin l1 b\n in l0\n jmp c")
        ans = (f"top: jmp !txavail w\nd: out l0 tsr\n jmp txavail d\nw: jmp txavail d\n jmp pin l2 w\n ld x {skip}\nt: jmp pin l2 top\n jmp pin l1 t\n"
               "s: jmp pin l2 top\n jmp !pin l1 s\n jmp x-- t\n"
               "v: jmp pin l2 top\n jmp pin l1 v\na: jmp pin l2 top\n jmp !txavail a\n out l0 tsr\nu: jmp pin l2 top\n jmp !pin l1 u\n jmp v")
    return cmd, rep, ans


# With a constant-1 lane and CPHA=1 the sampling edge leaves SCK at its idle level, so "high" after turning.
RELEASE = "top: wait low l2\n in l2\n push\n wait high l2\n in l2\n push\n jmp top"

def firmware(guard, feeder, back):
    """The rule of the learner in the byte-engine: a trace, the words since CS fell, the place where all of them fit."""
    pump = "" if feeder or not back else """
        in   r2, 0x6B
        andi r2, 0x40
        bne  pumped
        ld   r3, [r0+3]
        ld   r2, [r3]
        out  r2, 0x6C
        addi r3, r3, 1
        cmpi r3, 0xC0
        bne  keep
        li   r3, 0xA0
keep:   st   r3, [r0+3]
pumped:
"""
    rel = "" if guard else """
        in   r2, 0x6B
        andi r2, 0x20
        beq  loop
        in   r1, 0x6D
        ld   r2, [r0+1]
        beq  loop
        cmpi r1, 0
        bne  off
        ldi  r1, 0x18
        out  r1, 0x82
        b    loop
off:    ldi  r1, 0
        out  r1, 0x82
"""
    return f"""
        b    loop
        .word 0
        .word 0x100
        .word 0xA0
loop:   {pump}
        in   r2, 0x0B
        andi r2, 0x20
        bne  cmd
        in   r2, 0x2B
        andi r2, 0x20
        bne  rep
        {rel}
        b    loop
cmd:    in   r1, 0x0D
        cmpi r1, 0
        bne  got
        li   r5, 0x90
        ldi  r6, 0
        ldi  r1, 0
        lui  r1, 2
        st   r1, [r5]
        addi r5, r5, 1
        b    loop
rep:    in   r1, 0x2D
got:    ld   r2, [r0+1]
        bne  speak
learn:  ld   r3, [r0+2]
        st   r1, [r3]
        addi r3, r3, 1
        st   r3, [r0+2]
        b    loop
speak:  st   r1, [r5]
        addi r5, r5, 1
        cmpi r6, 0
        beq  scan
        ld   r2, [r6]
        sub  r2, r1
        bne  scan
        addi r6, r6, 1
        b    say
scan:   ld   r3, [r0+2]
        st   r1, [r3]
        li   r3, 0x100
        ldi  r6, 0
next:   ld   r2, [r3]
        addi r3, r3, 1
        xor  r2, r1
        bne  next
        ld   r2, [r0+2]
        addi r2, r2, 1
        sub  r2, r3
        beq  loop
        addi r4, r3, -2
        addi r1, r5, -2
cnt:    cmpi r1, 0x90
        beq  full
        ld   r2, [r4]
        ld   r7, [r1]
        sub  r2, r7
        bne  no
        addi r4, r4, -1
        addi r1, r1, -1
        b    cnt
no:     ld   r1, [r5-1]
        b    next
full:   addi r6, r3, 0
say:    ld   r2, [r6]
        mov  r4, r2
        shri r4, 8
        bne  loop
        out  r2, 0x4C
        b    loop
"""


# The busy line's words worked out on the way: add, key, turn
COMPUTE = """
        li   r3, {}
        li   r4, {}
        li   r5, {}
loop:   add  r3, r4
        mov  r2, r3
        xor  r2, r5
        mov  r6, r2
        shri r6, 13
        shli r2, 3
        or   r2, r6
wait:   in   r6, 0x6B
        andi r6, 0x40
        bne  wait
        out  r2, 0x6C
        b    loop
"""


# Only what the byte-engine still has to do beside the learner
def helper(guard, feeder, back):
    if guard:
        if feeder or not back:
            return None
        return """
        li   r3, 0xA0
loop:   in   r2, 0x6B
        andi r2, 0x40
        bne  loop
        ld   r2, [r3]
        out  r2, 0x6C
        addi r3, r3, 1
        cmpi r3, 0xC0
        bne  loop
        li   r3, 0xA0
        b    loop
"""
    return """
        b    begin
        .word 0
begin:  li   r3, 0x18
loop:   waitev 8                   ; CS fell
        in   r1, 0x6D
        ld   r2, [r0+1]
        beq  skip
        out  r3, 0x82
skip:   waitev 8                   ; CS rose: let go first, tidy up later
        out  r0, 0x82
        in   r1, 0x6D
        b    loop
"""


class Bus:
    """The controller, and the real device while it is there."""

    def __init__(self, b, d, half):
        self.b, self.d, self.h, self.device = b, d, half, True
        self.flip = d["cpol"] ^ d["cpha"]       # SCK level = sampling level ^ flip
        b.ui = 1 << CS | 1 << ONE | d["cpol"] << SCK
        self.line, self.miso = [], None         # the busy line, what the real device drives

    def clock(self, n):
        """Clocks one at a time only where something can happen on the pins."""
        b, s = self.b, self.b.sim
        while n > 0:
            s.ui_in = b.spi | b.ui
            k = s.quiet(n)
            n -= k
            b.n += k
            out, oe = s.uio_out, s.uio_oe
            v = (out & oe | ~oe & 0xFF)
            if self.miso is not None:
                assert not oe & 1, "two drivers"
                v = v & ~1 | self.miso
            s.uio_in = v & 0xFF
            self.v, self.oe = v, oe
            if not self.line or self.line[-1][1] != v >> 1 & 1:
                self.line.append((b.n, v >> 1 & 1))

    def set(self, pin, level):
        self.b.ui = self.b.ui & ~(1 << pin) | level << pin

    def transfer(self, cmd, n, stop=None):
        """n reply bytes; `stop`: raise CS after so many sampling edges. Returns the bytes, clocks until MISO was let go."""
        d, h, got = self.d, self.h, []
        reply = [x for v in d["table"].get(cmd, []) for x in (v >> i & 1 for i in range(7, -1, -1))]
        total, lead = 8 + d["dummy"] + 8 * n, 8 + d["dummy"]
        bit = lambda k: cmd >> 7 - k & 1 if k < 8 else 0
        mis = lambda k: reply[k - lead] if self.device and 0 <= k - lead < len(reply) else 1
        self.set(CS, 0)
        if self.device:
            self.miso = 1
        if not d["cpha"]:
            self.set(MOSI, bit(0))
        self.clock(max(h, 30))
        for k in range(total if stop is None else stop):
            if d["cpha"]:                       # shift, then sample
                self.set(SCK, 1 ^ d["cpol"]); self.set(MOSI, bit(k))
                if self.device:
                    self.miso = mis(k)
                self.clock(h)
                got.append(self.v & 1); self.set(SCK, d["cpol"])
                self.clock(h)
            else:
                got.append(self.v & 1); self.set(SCK, 1 ^ d["cpol"])
                self.clock(h)
                self.set(SCK, d["cpol"]); self.set(MOSI, bit(k + 1) if k + 1 < total else 0)
                if self.device:
                    self.miso = mis(k + 1)
                self.clock(h)
        self.set(CS, 1)
        self.miso = None
        free = None
        for t in range(1, 121):
            self.clock(1)
            if not self.oe & 1:
                free = t
                break
        bits = got[lead:]
        return [sum(x << 7 - i for i, x in enumerate(bits[8 * j:8 * j + 8])) for j in range(n)] if stop is None else None, free


def play(d, half, mix, back, seed, detail=None, bit=B_BIT, after=None, compute=False, cuts=True):
    L, F, G, D = (c in mix for c in "LFGD")
    assert G or not back
    b, rng = Bench(1), random.Random(f"play {seed}")
    bus = Bus(b, d, half)
    b.clock = bus.clock                         # the host's own transfers must not hide what the pins do
    bus.clock(5)
    turn = {"inv_in"} if bus.flip else set()
    cmd, rep, ans = programs(d, G)
    lanes = {0: set(), 1: turn, 2: set(), 3: set()}
    ui = R.ui
    common = dict(div=1, lanein1=R.lane_in(ui(CS), ui(ONE)))
    b.setup_engine(0, assemble(cmd), shift=R.shift_cfg(9, 9, False, False, False, True), lanecfg=R.lane_cfg(lanes), lanein0=R.lane_in(ui(MOSI), ui(SCK)), **common)
    b.setup_engine(1, assemble(rep), shift=R.shift_cfg(8, 8, False, False, False, True), lanecfg=R.lane_cfg(lanes), lanein0=R.lane_in(UIO, ui(SCK)), **common)
    b.setup_engine(2, assemble(ans), shift=R.shift_cfg(8, 8, False, False, True, False), lanecfg=R.lane_cfg({**lanes, 0: {"oe"}}), lanein0=R.lane_in(UIO, ui(SCK)), **common)
    if G:
        for e in (0, 1, 2):
            b.write(R.glob(0xB4 + e), ui(CS) | 1 << 5 | 1 << 6 | 1 << 8 | (1 << 12 if e == 2 else 0))
    else:
        b.setup_engine(3, assemble(RELEASE), shift=R.shift_cfg(8, 8), lanecfg=0, lanein0=0, **common)
    if back:
        b.write(RING, d["ring"])
        b.setup_engine(3, assemble(" wait txavail\n set l0=0\n.wrap_target\n out l0 tsr\n.wrap"), div=bit, shift=R.shift_cfg(0, 0, True, True, True, False), lanecfg=R.lane_cfg({0: {"oe"}}))
        b.write(R.glob(R.G_PINSEL) + 1, R.pinsel(3, 0))
    text = helper(G, D, back) if L else firmware(G, D, back)
    if compute:
        assert L and G and back
        first, add, key = d["ring"][0], d["ring"][1] | 1, d["ring"][2]
        text, D = COMPUTE.format(first, add, key), False
    if text:
        code, _ = basm(text)
        assert len(code) <= CTX, len(code)
        b.write(R.SRAM_BASE, code)
    b.write(R.glob(R.G_CTRL), 0x800 if F else 0)
    if L:
        b.write(R.glob(0xAD), 1 << 2); b.write(R.glob(0xAA), 0); b.write(R.glob(0xA9), 1 << 7 | 2 << 5 | 1 << 3)
        b.write(R.glob(0xA8), 3 << 12 | 0x100 | 1 << 4 | 1)
    if back and D:
        b.write(R.glob(0xC1), [RING, 0]); b.write(R.glob(0xC0), 0x80 | 8 | 4 << 4 | 3)
    b.write(R.glob(R.G_CTRL), (0x100 if text else 0) | 7 | 8 * (back or not G))
    bus.clock(400)
    items = d.get("items") or [[(c, d["table"][c])] for c in d["order"]]
    for item in items:                          # the lesson
        for c, reply in item:
            d["table"][c] = reply
            r, _ = bus.transfer(c, len(reply))
            assert r == reply
            bus.clock(rng.randint(1500, 2500))
    if L:
        b.write(R.glob(0xA8), 3 << 12 | 0x100 | 1 << 4 | 2)
    if text and not (L and G):
        b.write(R.SRAM_BASE + 1, 1)
    if G:
        b.write(R.glob(R.G_PINSEL), R.pinsel(2, 0))
    bus.device, frees, right = False, [], 0
    bus.clock(1500)
    for q in range(24):
        item = rng.choice(items)
        c, reply = item[0]
        if cuts and rng.random() < 0.25:
            bus.transfer(c, len(reply), stop=rng.randint(1, 8 + d["dummy"] + 8 * len(reply) - 1))
            bus.clock(rng.randint(300, 2500))
            item = rng.choice(items)
        good = True
        for c, reply in item[:-1]:
            good &= bus.transfer(c, len(reply))[0] == reply
            bus.clock(rng.randint(300, 2500))
        c, reply = item[-1]
        r, free = bus.transfer(c, len(reply))
        good &= r == reply
        frees.append(free)
        right += good
        if detail is not None:
            detail.append((c, reply, r, free))
        if after is not None:
            after(b, good)
        bus.clock(rng.randint(300, 2500))
    line = True
    if back:                                    # every bit in its place, the ring over and over
        t0 = next(t for t, v in bus.line if v == 0)
        want, lev, at, k = [], 1, t0, 0
        moves = [t for t, v in bus.line if t >= t0]
        n = (b.n - t0) // bit - 2
        words = d["ring"]
        if compute:
            words, v = [], first
            for _ in range(n // 16 + 1):
                v = v + add & 0xFFFF
                w = v ^ key
                words.append((w << 3 | w >> 13) & 0xFFFF)
        seq = [0] + [words[i // 16 % len(words)] >> i % 16 & 1 for i in range(n)]
        edges = [t0] + [t0 + bit * i for i in range(1, n + 1) if seq[i] != seq[i - 1]]
        line = moves[:len(edges)] == edges
    return right, line, max((f for f in frees if f), default=None) if None not in frees else None


def one(a):
    seed, mix, back, name = a
    d = draw(random.Random(f"{name} {seed}"))
    ok, free, solo = [], None, []
    for h in HALVES:
        right, line, f = play(d, h, mix, back, seed)
        if right == 24:
            solo.append(h)
            if line and f:
                ok.append(h)
                free = f
        elif solo and h < min(solo) / 2:
            break
    return dict(seed=seed, mix=mix, back=back, dummy=d["dummy"], ok=ok, answers=solo, free=free)


def busy(a):
    """SCK stays at STEADY; how fast may the busy line be?"""
    seed, mix, compute, name = a
    d = draw(random.Random(f"{name} {seed}"))
    ok = []
    for bit in BUSY:
        right, line, f = play(d, STEADY, mix, True, seed, bit=bit, compute=compute)
        if right == 24 and line and f:
            ok.append(bit)
    return dict(seed=seed, mix=mix, dummy=d["dummy"], ok=ok, answers=[], free=None)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mix", default="")
    p.add_argument("--back", action="store_true")
    p.add_argument("--busy", action="store_true", help="shrink the busy line's bit time instead, with SCK slow")
    p.add_argument("--compute", action="store_true", help="with --busy: the byte-engine works out the words, they are not in memory")
    p.add_argument("--seeds", type=int, default=20)
    p.add_argument("--first", type=int, default=1)
    p.add_argument("--name", default="practice")
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        for row in pool.imap(busy if a.busy else one, [(s, a.mix, a.compute if a.busy else a.back, a.name) for s in range(a.first, a.first + a.seeds)]):
            print(json.dumps(row), flush=True)
