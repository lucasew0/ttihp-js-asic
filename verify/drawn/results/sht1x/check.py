"""Tests the judge: right devices must pass every run, each device in wrong/ must be refused.

    python check.py                40 runs of every scenario with the right ones, 10 with each wrong one
    python check.py --runs 400     more runs with the right ones"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench

p = argparse.ArgumentParser()
p.add_argument("--runs", type=int, default=40)
p.add_argument("--seed", default="check")
a = p.parse_args()
judge, ok = os.path.join(HERE, "judge.py"), True

for name in ("reference.py", "right/limits.py"):
    res = bench.trial(judge, os.path.join(HERE, name), True, a.runs, 0, a.seed)
    print(f"{name} (has to pass)")
    for scenario in dict.fromkeys(r[0] for r in res):
        runs = [r for r in res if r[0] == scenario]
        right = sum(not r[2] for r in runs)
        ok &= right == len(runs)
        print(f"    {scenario}: {right} of {len(runs)} runs right")
    for r in [r for r in res if r[2]][:3]:
        print(f"    FAILED {r[0]}, run {r[1]}: {r[2][0][1]}")

print("\nwrong/ (each has to be refused; 10 runs of every scenario)")
refused = 0
files = sorted(f for f in os.listdir(os.path.join(HERE, "wrong")) if f.endswith(".py"))
for f in files:
    res = bench.trial(judge, os.path.join(HERE, "wrong", f), True, 10, 0, a.seed)
    names = list(dict.fromkeys(r[0] for r in res))
    count = {n: sum(bool(r[2]) for r in res if r[0] == n) for n in names}
    first = min((r[1] + 1 for r in res if r[2]), default=None)
    refused += first is not None
    print(f"    {f[:-3]:<29} " + (f"refused in run {first}" if first else "ACCEPTED") + "; failures of 10: " + ", ".join(f"{n} {c}" for n, c in count.items()))
    bad = [r for r in res if r[2]]
    if bad:
        print(f"        {bad[0][2][0][1]}")
ok &= refused == len(files)
print(f"\n{refused} of {len(files)} wrong devices refused")
print("PASS" if ok else "FAIL")
sys.exit(not ok)
