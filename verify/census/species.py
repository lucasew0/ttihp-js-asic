"""python census/species.py [--campaigns N] [--runs N] [--triples N] [--jobs N]

How much of the bit-engine have random runs not seen, and does the estimate (count.py) know it? A species is a pair of
situations (unseen/), or with --triples one of N drawn combinations of three. The truth comes from the solver: every species is
reached or proved impossible."""

import argparse
import json
import os
import random
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import count  # noqa: E402
import dice  # noqa: E402
import numpy as np  # noqa: E402

from unseen import hunt  # noqa: E402
from unseen.play import Player, as_run  # noqa: E402
from unseen.situations import watched  # noqa: E402

N = hunt.N
MARKS = (100, 300, 1000, 3000, 10000, 30000, 100000, 300000)


def files(src):
    return [os.path.join(src, f) for f in ("braavos_bit_engine.v", "braavos_fifo.v")]


def pairs(src):
    """(every pair, which of them happen)"""
    with open(os.path.join(HERE, "..", "unseen", "runs.json")) as f:
        runs = json.load(f)
    player = Player(files(src), look=True)
    never = set(hunt.unseen(hunt.together(v for r in runs for v in player.play(r))))
    every = hunt.unseen(hunt.together([]))
    assert len(hunt.impossible(hunt.Engine(src), never)) == len(never)
    return every, [p not in never for p in every]


def triples(src, number, seed="triples", clocks=45):
    """(so many combinations of three, which of them happen). Those the solver reaches are played: Verilog and model must agree."""
    r, some = random.Random(seed), set()
    while len(some) < number:
        t = tuple(sorted(r.sample(range(2 * N), 3)))
        if len({x % N for x in t}) == 3:
            some.add(t)
    some = sorted(some)
    every, happens = pairs(src)
    never = {p for p, h in zip(every, happens) if not h}
    hopeless = {t for t in some if {t[:2], t[1:], t[::2]} & never}
    e = hunt.Engine(src)
    found, left = hunt.reach(e, set(some) - hopeless, clocks)
    assert left <= hunt.impossible(e, left | never), "the solver leaves some open"
    player = Player(files(src), look=True)
    for n, (k, v) in enumerate({id(v): (k, v) for k, v in found.values()}.values()):
        player.play(as_run(k, v, n))
    return some, [t in found for t in some]


def campaign(job):
    """[(runs, how many runs showed each species)] of one series of runs"""
    src, name, runs, species = job
    s = np.array(species)
    field, seen, out = dice.Field(files(src)), np.zeros(len(s), np.int32), []
    for k in range(runs):
        rows = field.run(random.Random(f"census {name} {k}"))
        if s.shape[1] == 2:
            seen += hunt.together(rows)[s[:, 0], s[:, 1]]
        else:
            b = np.array([[v >> j & 1 for j in range(N)] for v in rows], bool)
            b = np.concatenate([b, ~b], 1).T
            seen += (b[s[:, 0]] & b[s[:, 1]] & b[s[:, 2]]).any(1)
        if k + 1 in MARKS:
            out.append((k + 1, seen.copy()))
    return out


def table(rows, truth):
    """rows: one list as `campaign` gives it for each series"""
    print(f"{truth} species exist\n\n| runs | seen | missed | Chao guesses missed | its 95 % range holds the truth | jackknife guesses missed | new until next line: guess, came |\n|---|---|---|---|---|---|---|")
    for m in range(len(rows[0])):
        n = rows[0][m][0]
        c = [r[m][1] for r in rows]
        have = [int((x > 0).sum()) for x in c]
        mean = lambda v: f"{sum(v) / len(v):,.0f}"  # noqa: E731
        chao = [count.chao2(x, n) for x in c]
        more = ""
        if m + 1 < len(rows[0]):
            far = rows[0][m + 1][0]
            more = mean([count.later(x, n, far - n) for x in c]) + ", " + mean([(r[m + 1][1] > 0).sum() - h for r, h in zip(rows, have)])
        print(f"| {n:,} | {mean(have)} | {mean([truth - h for h in have])} | {mean([a[0] - h for a, h in zip(chao, have)])} "
              f"| {sum(a <= truth <= b for _, a, b in chao)} of {len(c)} | {mean([count.jackknife(x, n) - h for x, h in zip(c, have)])} | {more} |")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=os.path.join(HERE, "..", "..", "src"))
    p.add_argument("--campaigns", type=int, default=8)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--runs", type=int, default=3000)
    p.add_argument("--triples", type=int)
    p.add_argument("--jobs", type=int, default=os.cpu_count())
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as d:
        src = watched(a.src, d)
        species, happens = triples(src, a.triples) if a.triples else pairs(src)
        print(f"{len(species)} species, {len(species) - sum(happens)} of them proved impossible", flush=True)
        with ProcessPoolExecutor(a.jobs) as pool:
            rows = list(pool.map(campaign, [(src, f"{a.first + k}", a.runs, species) for k in range(a.campaigns)]))
        ok = np.array(happens)
        assert not any((x[~ok] > 0).any() for r in rows for _, x in r), "a run shows something that is proved impossible"
        table(rows, sum(happens))


if __name__ == "__main__":
    main()
