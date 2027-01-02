"""Tests the judge: the reference has to pass 40 of 40 runs of every scenario, each device in wrong/ has to fail within 10 runs.

    python check.py [runs of the reference] [seed]"""

import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    seed = sys.argv[2] if len(sys.argv) > 2 else "practice"
    jobs = os.cpu_count() or 4
    judge, ok = os.path.join(HERE, "judge.py"), True
    print("reference")
    right = {}
    for name, i, failures, _, _ in bench.trial(judge, os.path.join(HERE, "reference.py"), True, runs, seed=seed, jobs=jobs):
        right.setdefault(name, []).append(not failures)
        if failures:
            print(f"    {name}, run {i}: {failures[0][1]}")
    for name, r in right.items():
        print(f"    {name}: {sum(r)} of {len(r)} runs right")
        ok &= all(r)
    print("wrong devices: runs refused of 10 in each scenario (" + ", ".join(right) + "), and the first reason")
    for path in sorted(glob.glob(os.path.join(HERE, "wrong", "*.py"))):
        refused, why = {n: 0 for n in right}, None
        for name, i, failures, _, _ in bench.trial(judge, path, True, 10, seed=seed, jobs=jobs):
            refused[name] += bool(failures)
            if any("the judge or the reference stopped" in why for _, why in failures):
                print("    a program stopped:", path, failures[0][1])
                ok = False
            why = why or (failures and f"{name}, run {i}: {failures[0][1]}")
        ok &= any(refused.values())
        print(f"    {os.path.basename(path)[:-3]:<24} {' '.join(f'{n:>2}' for n in refused.values())}   {'refused' if why else 'ACCEPTED'}  {why or ''}")
    print("PASS" if ok else "FAIL")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
