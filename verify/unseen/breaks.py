"""python unseen/breaks.py [--count N] [--seed S] [--random] [--rare FILE ...]

Faults that act only while two situations meet (situations.breakable), one at a time: how many do the runs notice, and with
--random, how many does the random test of fuzz/ (about 5 s for each fault that it misses)? With --rare only pairs that are
missing in these recordings (see watch_fuzz.py)."""

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

from lib import sim  # noqa: E402

from unseen import hunt, play, situations  # noqa: E402


def notices(files, runs, pair, effect):
    player = play.Player(files, fa=pair[0], fb=pair[1], fe=effect)
    for run in runs:
        try:
            player.play(run)
        except AssertionError:
            return True
    return False


def random_notices(src, pair, effect):
    env = dict(os.environ, VERIFY_SRC=src, FUZZ_FIRST="1", UNSEEN_FAULT=f"{pair[0]},{pair[1]},{effect}", PYTHONPATH=".")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-p", "unseen.breaks", "fuzz", "-k", "bit_engine"],
                       cwd=os.path.join(HERE, ".."), env=env, capture_output=True, text=True)
    assert r.returncode in (0, 1), r.stdout + r.stderr
    return r.returncode == 1


def pytest_sessionstart():
    """As a pytest plugin: every simulated engine has the fault from UNSEEN_FAULT."""
    create, fault = sim.Sim.__init__, [int(x) for x in os.environ["UNSEEN_FAULT"].split(",")]

    def init(self, *a, **k):
        create(self, *a, **k)
        self.fa, self.fb, self.fe = fault
    sim.Sim.__init__ = init


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=os.path.join(HERE, "..", "..", "src"))
    p.add_argument("--count", type=int, default=300)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--random", action="store_true")
    p.add_argument("--rare", nargs="+", metavar="FILE")
    a = p.parse_args()
    with open(os.path.join(HERE, "runs.json")) as f:
        runs = json.load(f)
    with tempfile.TemporaryDirectory() as d:
        names = ("braavos_bit_engine.v", "braavos_halfedge.v", "braavos_fifo.v")
        look = situations.watched(a.src, os.path.join(d, "look"))
        player = play.Player([os.path.join(look, n) for n in names], look=True)
        happen = hunt.together(v for r in runs for v in player.play(r))
        never = set(hunt.unseen(happen))
        pool = [q for q in hunt.unseen(hunt.seen(a.rare) if a.rare else hunt.together([])) if q not in never]
        pairs = random.Random(a.seed).sample(pool, min(a.count, len(pool)))
        src = situations.breakable(a.src, os.path.join(d, "break"))
        files = [os.path.join(src, n) for n in names]
        faults = [(q, k % len(situations.EFFECTS) + 1) for k, q in enumerate(pairs)]
        ours = [notices(files, runs, *f) for f in faults]
        print(f"{len(faults)} faults, one pair each: the runs notice {sum(ours)}")
        if a.random:
            with ThreadPoolExecutor(os.cpu_count()) as pool:
                other = list(pool.map(lambda f: random_notices(src, *f), faults))
            print(f"the random test notices {sum(other)}, {sum(y and not x for x, y in zip(ours, other))} of them missed by the runs")


if __name__ == "__main__":
    main()
