"""Shows that the judge accepts the reference (40 of 40 runs of every scenario) and refuses every device in wrong/ within 10 runs.

    python check.py [SEED]"""

import glob
import os
import sys

import bench

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    seed = sys.argv[1] if len(sys.argv) > 1 else "check"
    judge, ref = os.path.join(HERE, "judge.py"), os.path.join(HERE, "reference.py")
    good, names = True, list(bench.load_module(judge).SCENARIOS)
    res = bench.trial(judge, ref, True, runs=40, seed=seed)
    for n in names:
        right = sum(not r[2] for r in res if r[0] == n)
        good &= right == 40
        print(f"reference, {n}: {right} of 40 runs right")
    print("\nwrong devices: failed runs of 10 in each scenario (" + ", ".join(names) + "), and the first message")
    wrong = sorted(glob.glob(os.path.join(HERE, "wrong", "*.py")))
    refused = 0
    for path in wrong:
        res = bench.trial(judge, path, True, runs=10, seed=seed)
        bad = [sum(bool(r[2]) for r in res if r[0] == n) for n in names]
        refused += any(bad)
        why = next((r[2][0][1] for r in res if r[2]), "NOT REFUSED")
        print(f"{os.path.basename(path)[:-3]:>26} {' '.join(f'{b:2}' for b in bad)}   {why}")
    good &= refused == len(wrong)
    print(f"\n{refused} of {len(wrong)} wrong devices refused\n" + ("PASS" if good else "FAIL"))
    return not good


if __name__ == "__main__":
    sys.exit(main())
