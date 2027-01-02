"""Shows what the judge is worth: it accepts the reference (and every device in right/) in 40 of 40 runs of every scenario, and refuses every
device in wrong/ within 10 runs.

    python check.py [--seed TEXT]"""

import argparse
import glob
import os
import sys

import bench

HERE = os.path.dirname(os.path.abspath(__file__))
JUDGE = os.path.join(HERE, "judge.py")


def count(device, runs, seed):
    """{scenario: number of right runs}, and the first failure"""
    right, why = {}, None
    for name, i, failures, _, _ in bench.trial(JUDGE, device, reference=True, runs=runs, seed=seed, jobs=os.cpu_count() or 4):
        right[name] = right.get(name, 0) + (not failures)
        if failures and not why:
            why = f"{name}, run {i}: {failures[0][1]}"
    return right, why


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seed", default="check")
    seed, ok = a.parse_args().seed, True
    for device in [os.path.join(HERE, "reference.py")] + sorted(glob.glob(os.path.join(HERE, "right", "*.py"))):
        right, why = count(device, 40, seed)
        good = all(n == 40 for n in right.values())
        ok &= good
        print(f"{'accepted' if good else 'REFUSED '} {os.path.relpath(device, HERE)}: " + ", ".join(f"{s} {n}/40" for s, n in right.items()) + (f"\n    {why}" if why else ""))
    wrong = sorted(glob.glob(os.path.join(HERE, "wrong", "*.py")))
    names, refused = list(bench.load_module(JUDGE).SCENARIOS), 0
    print(f"\nFailed runs of 10 in: {', '.join(names)}")
    for device in wrong:
        right, why = count(device, 10, seed)
        bad = [10 - right[s] for s in names]
        refused += any(bad)
        print(f"{'refused ' if any(bad) else 'ACCEPTED'} {os.path.basename(device)[:-3]:<28}" + "".join(f"{n:>4}" for n in bad) + f"   {why}")
    ok &= refused == len(wrong)
    print(f"\n{refused} of {len(wrong)} wrong devices refused\n{'PASS' if ok else 'FAIL'}")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
