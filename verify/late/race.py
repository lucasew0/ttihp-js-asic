"""python verify/late/race.py [--seeds N]: made-up frame formats, a host that pauses, and who notices a stretched frame.

The truth comes from neither the flag nor the FIFO: the same program runs in the Python model with a queue that never
empties, and the wire must change at the same clocks. A frame is stretched when it does not."""

import argparse
import collections
import multiprocessing
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../heldout"))
from bench import UIO, Bench, R, assemble  # noqa: E402
from model.engine import Engine, Fifos  # noqa: E402

FRAMES = 6


def shape(rng):
    """A made-up frame format: line code, stuffing, word size, bit order, bit time, clock wire, length, and how a frame starts."""
    code, word = rng.choice(["raw", "nrzi", "manchester"]), rng.randint(4, 16)
    words = rng.randint(2, 240 // word if word * 12 > 240 else 12)
    clocked = code != "manchester" and rng.random() < 0.3
    hold = rng.randint(0, 3)
    f = dict(code=code, word=word, words=words, clocked=clocked, lsb=rng.random() < 0.5, tick=rng.uniform(50, 400),
             stuff=rng.randint(3, 6) if rng.random() < 0.3 else 0, waits=rng.random() < 0.5)
    body = f"out l0 tsr side 0 [{hold}]\n nop side 1 [{hold}]" if clocked else f"out l0 tsr [{hold + 1}]"
    if f["waits"]:                                              # idles in a WAIT, counts the bits of a frame
        f["text"] = f""".wrap_target
                wait txavail
                ld x {word * words - 1}
            b:  {body}
                jmp x-- b
                set l0=1
            .wrap"""
    else:                                                       # idles in the OUT; started once the queue has words
        f["text"] = f".wrap_target\n {body}\n .wrap"
    return f


def ideal(b, words, n):
    """Clocks at which lanes 0 and 1 change when the data is always there."""
    m, left, last, moves = Engine(True), list(words), 3, []
    for reg, v in b.regs:
        m.write(reg, v, 0)
    m.write(R.E_LANECFG, 0, 0)                                  # lanes in, as with nothing on the wires; the levels are read directly
    m.write(15, 15, 0)
    m.start()
    for t in range(n):
        a = m.step(b.prog[m.s.pc], 0, Fifos(left[0] if left else 0, int(not left), 0))
        if a.tx_pop:
            left.pop(0)
        if m.s.lanes & 3 != last:
            moves.append((t, m.s.lanes & 3))
        last = m.s.lanes & 3
        if not left and not m.s.tx_cnt and m.s.delay == 0 and moves and t - moves[-1][0] > 60 * b.unit:
            break
    return moves


def one(seed):
    rng = random.Random(f"late {seed}")
    f = shape(rng)
    b = Bench(seed)
    code = {} if not f["stuff"] else dict(tx_stuff=True, stuff_n=f["stuff"])
    b.engine(0, f["text"], f["tick"], out={0: UIO, 1: UIO + 1}, bits=f["word"] & 15, lsb=f["lsb"], tx=f["code"], ss=1, **code)
    b.prog = list(assemble(f["text"]).words) + [0] * 32
    b.regs = [(r, b.read(R.eng(0, r))) for r in range(1, 11)]
    b.unit = round(f["tick"] / 1000 * 60) + 1
    n = 0
    seen = []
    for _ in range(FRAMES):
        # the frame starts on a level that its first bit changes, so that the first edge marks its start
        while True:
            words = [rng.getrandbits(f["word"]) for _ in range(f["words"])]
            moves = ideal(b, words, 400000)
            if moves and moves[0][0] <= 8 * b.unit:
                break
        b.write(R.eng(0, 0), 0)                                 # stop first: a starved OUT repeats its side-set
        b.write(R.eng(0, 15), 15)                               # lanes high
        b.idle(2)
        b.record()
        first = 1 if f["waits"] else min(4, len(words))
        b.write(R.eng(0, 14), 0x1F)
        if f["waits"]:
            b.go(0)
        b.write(R.eng(0, 12), words[0]) if first == 1 else [b.write(R.eng(0, 12), w) for w in words[:first]]
        if not f["waits"]:
            b.go(0)
        suspect, slow = False, rng.choice([0, 0.1, 0.4])
        for w in words[first:]:
            while (level := b.queued(0)) == 4:
                b.idle(0.5)
            if rng.random() < slow:
                b.idle(rng.uniform(0, 30))
                level = b.queued(0)
            suspect |= level == 0
            b.write(R.eng(0, 12), w)
        b.drained(0)
        b.wait((moves[-1][0] - moves[0][0]) / 60 / len(words) * 3 + 60 * b.unit / 60)
        flag = b.read(R.eng(0, 14)) >> 4 & 1
        got = [(t, v & 3) for t, v in b.pins[1:]]
        rel = lambda m: [(t - m[0][0], v) for t, v in m] if m else []
        got, want = rel(got), rel(moves)
        # the divider's fraction may start anywhere, which moves an edge by a clock; a lost tick is three clocks or more
        same = len(got) == len(want) and all(abs(t - u) <= 1 and v == w for (t, v), (u, w) in zip(got, want))
        seen.append((not same, flag, suspect))
    return seed, f, seen


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", type=int, default=100)
    a.add_argument("--first", type=int, default=1)
    a.add_argument("-v", action="store_true")
    a = a.parse_args()
    total = collections.Counter()
    with multiprocessing.Pool(4) as p:
        for seed, f, seen in p.imap_unordered(one, range(a.first, a.first + a.seeds)):
            for s in seen:
                total[s] += 1
            if a.v and any(x != y for x, y, _ in seen):
                print(seed, {k: v for k, v in f.items() if k != "text"}, seen)
    for name, i in (("LATE flag", 1), ("queue seen empty (what a host could do before)", 2)):
        count = lambda s, n: sum(v for k, v in total.items() if (k[0], k[i]) == (s, n))
        print(f"{name}: stretched frames noticed {count(True, 1)}, missed {count(True, 0)}; "
              f"good frames left alone {count(False, 0)}, suspected {count(False, 1)}")
