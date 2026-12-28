"""Learn a register device by listening, with firmware, and then let the feeder's lookup answer: the rival of the learner.

python standin/taught.py [--quiet-host] --seeds N --name NAME        (chip under test: VERIFY_SRC, with feeder, lookup and guards)
The devices are those of early.py: every answer of a device has the same length, 1 or 2 bytes, and depends on the command only.
The chip is told that length; the learner is not. The lesson: two engines write down command and answer, the byte-engine puts
the answer into a table of 256 words. After it the table answers without software: engine 0 hears the command, a channel looks it up
and engine 2 sends it. Cuts: some transfers end early, as in spi.py."""

import argparse
import json
import multiprocessing
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from early import HALVES, draw  # noqa: E402
from spi import CS, MOSI, ONE, SCK, UIO, Bench, Bus, R, assemble, basm  # noqa: E402

TABLE = 0x100
FEED, RUN, LOOK = 0xC0, 0x80, 0x400
COMMAND = "top: wait low l2\n clr rx\n ld x 7\nb: wait rise l1\n in l0\n jmp x-- b\nh: jmp h"
LISTEN = """
        li   r4, 0x100
loop:   in   r1, 0x0B
        andi r1, 0x20
        beq  loop
        in   r1, 0x0D
        add  r1, r4
wait:   in   r2, 0x2B
        andi r2, 0x20
        beq  wait
        in   r2, 0x2D
        st   r2, [r1]
        b    loop
"""


def play(d, half, seed, cuts=True):
    b, rng = Bench(1), random.Random(f"play {seed}")
    bus = Bus(b, d, half)
    b.clock = bus.clock
    bus.clock(5)
    skip, width = 8 + d["dummy"] - 1, 8 * d["n"] % 16
    lanes = {0: set(), 1: {"inv_in"} if bus.flip else set(), 2: set(), 3: set()}
    reply = f"top: wait low l2\n clr rx\n ld x {skip}\ns: wait rise l1\n jmp x-- s\n.wrap_target\n wait rise l1\n in l0\n.wrap"
    answer = (f"top: jmp txempty w\n out l0 tsr\n jmp top\nw: wait low l2\n ld x {skip}\ns: wait rise l1\n jmp x-- s\n"
              ".wrap_target\n wait fall l1\n out l0 tsr\n.wrap")
    ui = R.ui
    common = dict(div=1, lanein1=R.lane_in(ui(CS), ui(ONE)))
    shift = lambda n: R.shift_cfg(n, n, False, False, True, True)
    b.setup_engine(0, assemble(COMMAND), shift=shift(8), lanecfg=R.lane_cfg(lanes), lanein0=R.lane_in(ui(MOSI), ui(SCK)), **common)
    b.setup_engine(1, assemble(reply), shift=shift(width), lanecfg=R.lane_cfg(lanes), lanein0=R.lane_in(UIO, ui(SCK)), **common)
    b.setup_engine(2, assemble(answer), shift=shift(width), lanecfg=R.lane_cfg({**lanes, 0: {"oe"}}), lanein0=R.lane_in(UIO, ui(SCK)), **common)
    for e in (0, 1, 2):
        b.write(R.glob(0xB4 + e), ui(CS) | 1 << 5 | 1 << 6 | 1 << 8 | (1 << 12 if e == 2 else 0))
    b.write(R.SRAM_BASE, basm(LISTEN)[0])
    b.write(R.SRAM_BASE + TABLE, [0xFFFF] * 256)
    b.write(R.glob(R.G_CTRL), 0x100 | 3)
    bus.clock(400)
    for c in d["order"]:                        # the lesson
        r, _ = bus.transfer(c, d["n"])
        assert r == d["table"][c]
        bus.clock(rng.randint(1500, 2500))
    b.write(R.glob(R.G_CTRL), 0x200 | 0x20)     # no software from here on
    b.write(R.glob(FEED + 1), [TABLE, 1])
    b.write(R.glob(FEED), 2 << 11 | LOOK | RUN | 7 << 4)
    b.write(R.glob(R.G_CTRL), 4)
    b.write(R.glob(R.G_PINSEL), R.pinsel(2, 0))
    bus.device, right, frees = False, 0, []
    bus.clock(1500)
    for q in range(24):
        c = rng.choice(d["order"])
        if cuts and rng.random() < 0.25:
            bus.transfer(c, d["n"], stop=rng.randint(1, 8 + d["dummy"] + 8 * d["n"] - 1))
            bus.clock(rng.randint(300, 2500))
            c = rng.choice(d["order"])
        r, free = bus.transfer(c, d["n"])
        right += r == d["table"][c]
        frees.append(free)
        bus.clock(rng.randint(300, 2500))
    return right, None if None in frees else max(frees)


def one(a):
    seed, name = a
    d, ok, free = draw(random.Random(f"{name} {seed}")), [], None
    for h in HALVES:
        right, f = play(d, h, seed)
        if right == 24 and f:
            ok.append(h)
            free = f
        elif not ok or h < min(ok) / 2:
            if h < 100:
                break
    return dict(seed=seed, by="taught", dummy=d["dummy"], bytes=d["n"], ok=ok, free=free)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", type=int, default=20)
    p.add_argument("--name", default="practice")
    p.add_argument("--jobs", type=int, default=1)
    a = p.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        for row in pool.imap(one, [(s, a.name) for s in range(1, a.seeds + 1)]):
            print(json.dumps(row), flush=True)
