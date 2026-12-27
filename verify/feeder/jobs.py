"""python feeder/jobs.py [--seeds N] [--first S] [--by firmware|ahead|feeder]: made-up jobs that move words between memory and the queues.

A job is drawn at random: one to four engines, each sending words out of memory or writing down in memory what another one
sends, with its own word length, bit order and bit time. No gap is allowed: every bit on every line is checked in its place
and every received word in its place in memory. The bit time shrinks until the chip can't keep up.
`firmware` lets the byte-engine do the moving, and counts a job as done if either of two loops does it: one word at a time,
or two and three at a time. `ahead` is the same on a chip whose byte-engine can fetch ahead (patch 14)."""

import argparse
import json
import multiprocessing
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../heldout"))
from bench import UIO, Bench, R, basm  # noqa: E402

TIMES = (24, 16, 12, 10, 8, 7, 6, 5, 4, 3, 2, 1)
CODE, ROOM, MOST = 64, 112, 90                  # words of code, words of memory per engine, words moved at most
FEED = 0xC0


def draw(rng):
    n = rng.randint(1, 4)
    senders = rng.randint(1, n)
    line = [dict(word=rng.randint(8, 16), lsb=rng.random() < 0.5, slower=rng.choice((1, 1, 2, 3))) for _ in range(senders)]
    line[0]["slower"] = 1
    hears = [rng.randrange(senders) for _ in range(n - senders)]
    return dict(line=line, hears=hears, data=[[rng.getrandbits(16) for _ in range(ROOM)] for _ in range(senders)])


def home(e):
    return CODE + ROOM * e


def firmware(f, burst, fast):
    """r1 to r4 point at the next word of each engine."""
    n = len(f["line"])
    text = " li r7, 0x800\n out r7, 0x80\n" if fast else ""
    text += "".join(f" li r{e + 1}, {home(e)}\n" for e in range(n + len(f["hears"]))) + "top:\n"
    for e in range(n + len(f["hears"])):
        r, port = f"r{e + 1}", 32 * e
        text += f" in r7, {port + 11}\n"
        step = [f" ld r6, [{r}+{{k}}]\n out r6, {port + 12}\n", f" in r6, {port + 13}\n st r6, [{r}+{{k}}]\n"][e >= n]
        if not burst:
            text += f" andi r7, {0x40 if e < n else 0x20}\n {'bne' if e < n else 'beq'} n{e}\n"
        else:                                                   # queue nearly empty: three words; two have come in: two words
            text += f" shri r7, 9\n andi r7, 3\n bne n{e}\n" if e < n else f" shri r7, 12\n andi r7, 3\n beq n{e}\n"
        k = 1 if not burst else 3 if e < n else 2
        text += "".join(step.format(k=i) for i in range(k)) + f" addi {r}, {r}, {k}\nn{e}:\n"
    code, _ = basm(text + " b top\n")
    assert len(code) <= CODE
    return code


def play(f, ticks, by, burst=False, slow_host=0):
    b, n = Bench(1), len(f["line"])
    line, hears = f["line"], f["hears"]
    per_word = [l["word"] * l["slower"] * ticks for l in line]
    span = MOST * min(per_word)
    count = [span // p for p in per_word] + [span // per_word[s] for s in hears]
    for e, l in enumerate(line):
        b.engine(e, " wait txavail\n set l0=0\n.wrap_target\n out l0 tsr\n.wrap", ticks * l["slower"] * 1000 / 60, out={0: UIO + e},
                 bits=l["word"] & 15, lsb=l["lsb"])
        b.write(home(e), f["data"][e])
    for e, s in enumerate(hears, n):
        l = line[s]
        b.engine(e, " wait fall l0 resync\n.wrap_target\n in l0\n.wrap", ticks * l["slower"] * 1000 / 60, read={0: UIO + s},
                 rx_bits=l["word"] & 15, lsb=l["lsb"], autopush=True)
        b.write(home(e), [0] * ROOM)
    if by == "feeder":
        for e in range(n + len(hears)):
            b.write(R.glob(FEED + 4 * e + 1), [home(e), count[e]])
            b.write(R.glob(FEED + 4 * e), 0x80 | (e >= n) << 2 | e)
    else:
        b.write(R.SRAM_BASE, firmware(f, burst, by == "ahead"))
        b.write(R.glob(R.G_CTRL), 0x500)
    b.clock(500)
    b.record()
    b.write(R.glob(R.G_CTRL), (1 << n + len(hears)) - 1)
    b.clock(span + (200 if by != "feeder" else 1000))
    b.write(R.glob(R.G_CTRL), 0x2F0)
    pins = b.pins
    for e, l in enumerate(line):
        level, moves = 1, []
        for t, v in pins:
            if v >> e & 1 != level:
                level ^= 1
                moves.append(t)
        if not moves:
            return False
        w, step, k, at = l["word"], ticks * l["slower"], 0, moves[0]
        end = at + step * (1 + (count[e] - 1) * w)
        if any((t - at) % step for t in moves if t < end):
            return False
        for j, v in enumerate(f["data"][e][:count[e] - 1]):
            for i in range(w):
                while k < len(moves) and moves[k] <= at + step * (1.5 + j * w + i):
                    k += 1
                if 1 ^ k & 1 != v >> (i if l["lsb"] else w - 1 - i) & 1:
                    return False
    for e, s in enumerate(hears, n):
        want = [v & (1 << line[s]["word"]) - 1 for v in f["data"][s][:count[e] - 6]]
        if b.read(home(e), len(want)) != want:
            return False
    return True


def one(a):
    seed, by = a
    f = draw(random.Random(f"feeder {seed}"))
    ok = [t for t in TIMES if any(play(f, t, by, burst) for burst in ((False,) if by == "feeder" else (False, True)))]
    return dict(seed=seed, sends=len(f["line"]), hears=len(f["hears"]), ok=ok)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", type=int, default=100)
    a.add_argument("--first", type=int, default=1)
    a.add_argument("--by", choices=("firmware", "ahead", "feeder"), default="feeder")
    a = a.parse_args()
    with multiprocessing.Pool(4) as p:
        for row in p.imap(one, [(s, a.by) for s in range(a.first, a.first + a.seeds)]):
            print(json.dumps(row), flush=True)
