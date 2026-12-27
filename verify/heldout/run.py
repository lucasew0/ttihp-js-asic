"""python verify/heldout/run.py [name ...] [--seeds N] [--first S]: firmware for the drawn protocols, read back by sigrok."""

import argparse
import multiprocessing
import random
import time

import draw
import round1
import round2
import round3
import round4
from bench import Bench

HAVE = {n: getattr(r, n) for i, r in enumerate((round1, round2, round3, round4)) for n in draw.ORDER[12 * i:12 * i + 12]}


def lose_a_pulse(name, seed):
    """One level change of one wire, picked at random, never happens: the wire keeps its level until the next change."""

    def spoil(pins, wires):
        rng = random.Random(f"spoil {name} {seed}")             # the same pulse for every look at a recording
        moves = [(i, p) for i in range(1, len(pins)) for p in set(wires.values()) if (pins[i][1] ^ pins[i - 1][1]) >> p & 1]
        i, p = rng.choice(moves)
        out = [list(x) for x in pins]
        new = pins[i][1] >> p & 1
        while i < len(out) and out[i][1] >> p & 1 == new:
            out[i][1] ^= 1 << p
            i += 1
        return out
    return spoil


def one(job):
    name, seed, spoiled, slow = job
    t = time.time()
    b = Bench(f"{name} {seed}", lose_a_pulse(name, seed) if spoiled else None, slow)
    try:
        HAVE[name](b)
        bad = [f"line {next((i for i, (x, y) in enumerate(zip(got, want)) if x != y), min(len(got), len(want)))} of {len(want)}: "
               f"read {got[:60]}\n     want {want[:60]}" for got, want in b.results if got != want]
    except Exception as e:
        bad = [f"{type(e).__name__}: {e}"]
    return name, seed, sum(len(w) for _, w in b.results), sum(b.programs.values()), time.time() - t, "\n".join(bad)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("names", nargs="*", default=list(HAVE))
    a.add_argument("--seeds", type=int, default=1)
    a.add_argument("--first", type=int, default=1)
    a.add_argument("--slow", type=float, default=0, help="a host that pauses up to so many us before every word")
    a.add_argument("--spoil", action="store_true", help="control: one pulse of the record is lost, so every run should fail")
    a = a.parse_args()
    fails = 0
    with multiprocessing.Pool(4) as p:
        for n, s, items, size, t, bad in p.imap(one, [(n, s, a.spoil, a.slow) for s in range(a.first, a.first + a.seeds) for n in a.names]):
            fails += bool(bad)
            print(f"{n:10} seed {s}: {'FAIL' if bad else 'ok'}, {items} lines, {size} instructions, {t:.0f} s", bad[:1500], flush=True)
    raise SystemExit(f"{fails} failed" if fails else 0)
