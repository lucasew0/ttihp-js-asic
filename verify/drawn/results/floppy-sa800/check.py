"""Shows that the judge accepts the reference (40 runs of every scenario) and refuses every device in wrong/ (within 10 runs of every scenario).

    python check.py [--reference-only | --wrong-only] [--jobs 4]"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--reference-only", action="store_true"), p.add_argument("--wrong-only", action="store_true")
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    judge, good = os.path.join(HERE, "judge.py"), True
    names = list(bench.load_module(judge).SCENARIOS)
    if not a.wrong_only:
        for n in names:
            res = bench.trial(judge, os.path.join(HERE, "reference.py"), True, 40, only=n, seed="check", jobs=a.jobs)
            right = sum(not r[2] for r in res)
            good &= right == 40
            print(f"reference, {n}: {right} of 40 accepted", flush=True)
            for r in [r for r in res if r[2]][:3]:
                print("    run", r[1], r[2][0])
    if not a.reference_only:
        for f in sorted(os.listdir(os.path.join(HERE, "wrong"))):
            if not f.endswith(".py"):
                continue
            # scenario after scenario, ten runs of each at most, until one has refused it
            found = None
            for n in names:
                res = bench.trial(judge, os.path.join(HERE, "wrong", f), True, 10, only=n, seed="check", jobs=a.jobs)
                bad = [r for r in res if r[2]]
                if bad:
                    found = n, len(bad), bad[0]
                    break
            if found and "the judge or the reference stopped" in found[2][2][0][1]:
                print(f"{f[:-3]}: the device itself is broken: {found[2][2][0][1]}")
                found = None
            good &= found is not None
            if found:
                n, k, r = found
                print(f"{f[:-3]}: refused, {k} of 10 runs of '{n}', first in run {r[1] + 1}: {r[2][0][1]}", flush=True)
            else:
                print(f"{f[:-3]}: NOT REFUSED", flush=True)
    print("ALL RIGHT" if good else "NOT RIGHT")
    return not good


if __name__ == "__main__":
    sys.exit(main())
