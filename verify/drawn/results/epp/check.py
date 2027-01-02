"""Shows that the judge accepts the reference and refuses each device in wrong/.

    python check.py [--runs 40] [--wrong-runs 10] [--jobs 4]

The reference has to be right in all runs of every scenario. A wrong one is refused if at least one scenario has a wrong run within 10;
the table says how many of the 10 runs failed in each scenario. Exit code 0 if all is as it should be."""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench                                                                                                             # noqa: E402


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("--runs", type=int, default=40), p.add_argument("--wrong-runs", type=int, default=10), p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    judge, good = os.path.join(HERE, "judge.py"), True
    names = list(bench.load_module(judge).SCENARIOS)

    def failed(path, runs):
        res = bench.trial(judge, path, True, runs, 0, "check", None, a.jobs)
        first = next((f"{n}, run {i}: {f[0][1]}" for n, i, f, _, _ in res if f), "")
        broken = [f[0][1] for _, _, f, _, _ in res if f and "the judge or the reference stopped" in f[0][1]]
        return [sum(bool(r[2]) for r in res if r[0] == n) for n in names], first, broken

    f, first, _ = failed(os.path.join(HERE, "reference.py"), a.runs)
    print("reference.py: right runs of", a.runs)
    for n, x in zip(names, f):
        print(f"    {n}: {a.runs - x} of {a.runs}")
    if any(f):
        good = False
        print("    FIRST FAILURE:", first)

    print(f"\nwrong/: failed runs of {a.wrong_runs} in " + " | ".join(names))
    wrong = sorted(x for x in os.listdir(os.path.join(HERE, "wrong")) if x.endswith(".py"))
    refused = 0
    for x in wrong:
        f, first, broken = failed(os.path.join(HERE, "wrong", x), a.wrong_runs)
        ok = any(f) and not broken                        # a device that merely crashes proves nothing
        refused += ok
        print(f"{'refused ' if ok else 'ACCEPTED' if not broken else 'CRASHED '} {x[:-3]:<22} {' | '.join(f'{n:>2}' for n in f)}   {first[:230]}")
    print(f"\n{refused} of {len(wrong)} wrong devices refused")
    good = good and refused == len(wrong)
    print("ALL AS IT SHOULD BE" if good else "NOT IN ORDER")
    return not good


if __name__ == "__main__":
    sys.exit(main())
