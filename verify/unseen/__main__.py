"""python -m unseen [--src DIR] [--rounds N] [--out FILE]    writes the runs that pass through every possible pair of situations
python -m unseen --seen FILE ...                          what a recording of other tests (watch_fuzz.py, or the logs) leaves out

Works from the Verilog alone. A solver looks for the shortest way from the reset to each pair, the pairs it cannot reach are
proved impossible, and of all the runs that came out as few as possible are kept."""

import argparse
import json
import os
import tempfile
import time

import numpy as np

from unseen import hunt
from unseen.play import Player, as_run
from unseen.situations import watched

HERE = os.path.dirname(os.path.abspath(__file__))
CLOCKS, TIMES = 60, 3


def fewest(pool, wanted, times=1):
    """Greedy: always the run that adds most, until every pair has been in `times` of them (or in all that show it).
    pool: [(run, packed matrix of the pairs it shows)]"""
    size = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)
    goal = np.zeros((2 * hunt.N, 2 * hunt.N), bool)
    for p in wanted:
        goal[p] = True
    goal, shows, free, chosen = np.packbits(goal), np.stack([m for _, m in pool]), np.ones(len(pool), bool), []
    for n in range(times):
        left = goal.copy()                      # one more time: what the runs so far show n times or less
        count = np.zeros((len(goal) * 8,), np.int32)
        for k in chosen:
            count += np.unpackbits(shows[k])
        left &= np.packbits(count <= n)
        while True:
            gain = size[shows & left].sum(axis=1, dtype=np.int64) * free
            best = int(gain.argmax())
            if not gain[best]:
                break
            chosen.append(best)
            free[best] = False
            left &= ~shows[best]
        assert n or not left.any(), "a pair that the solver reached does not show in the Verilog"
    return [pool[k][0] for k in chosen]


def candidates(files, engine, rounds, say):
    """(runs with what they show, pairs that happen, pairs proved impossible)"""
    player = Player(files, look=True)
    every, pool = hunt.unseen(hunt.together([])), []
    found, left = hunt.reach(engine, every, CLOCKS)
    never, deepest = hunt.impossible(engine, left), max(k for k, _ in found.values())
    say(f"{len(every)} pairs: {len(found)} happen within {deepest + 1} clocks, {len(never)} proved impossible, {len(left) - len(never)} open")
    for seed in range(rounds):
        if seed:
            found, _ = hunt.reach(engine, found, deepest + 1, seed=seed)
        for n, (k, v) in enumerate({id(v): (k, v) for k, v in found.values()}.values()):
            run = as_run(k, v, n)
            pool.append((run, np.packbits(np.triu(hunt.together(player.play(run))))))
        say(f"{len(pool)} runs played, Verilog and golden model agree")
    return pool, set(found), never


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=os.path.join(HERE, "..", "..", "src"))
    p.add_argument("--rounds", type=int, default=3, help="more runs to choose from, about 90 seconds each")
    p.add_argument("--times", type=int, default=TIMES, help="in how many runs every pair happens")
    p.add_argument("--out", default=os.path.join(HERE, "runs.json"))
    p.add_argument("--seen", nargs="+", metavar="FILE")
    a = p.parse_args()
    begin = time.time()

    def say(*what):
        print(f"{time.time() - begin:5.0f} s", *what, flush=True)

    with tempfile.TemporaryDirectory() as d:
        src = watched(a.src, d)
        engine, files = hunt.Engine(src), [os.path.join(src, f) for f in ("braavos_bit_engine.v", "braavos_halfedge.v", "braavos_fifo.v")]
        if a.seen:
            missing = hunt.unseen(hunt.seen(a.seen))
            never = hunt.impossible(engine, missing)
            say(f"not in these files: {len(missing)} pairs, of which {len(never)} are proved impossible. The others:")
            return print("\n".join("  " + hunt.text(q) for q in missing if q not in never))
        pool, happen, _ = candidates(files, engine, a.rounds, say)
        runs = fewest(pool, happen, a.times)
    with open(a.out, "w") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, separators=(",", ":")) for r in runs) + "\n]\n")
    say(f"{len(runs)} runs have every pair in {a.times} of them, {sum(len(r['clocks']) for r in runs)} clocks besides setting up and running on")


if __name__ == "__main__":
    main()
