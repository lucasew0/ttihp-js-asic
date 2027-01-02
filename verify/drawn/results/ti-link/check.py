"""Shows that the judge accepts the reference (and three correct devices at the limits of the task) in 40 of 40 runs of every scenario,
and refuses each copy in wrong/ within 10 runs.     python check.py [seed]"""

import glob
import os
import sys

import bench

HERE = os.path.dirname(os.path.abspath(__file__))
JUDGE = os.path.join(HERE, "judge.py")
seed = sys.argv[1] if len(sys.argv) > 1 else "practice"
END = bench.load_module(JUDGE).END
ok = True

for path in ["reference.py", "limits/fast.py", "limits/slow.py", "limits/late.py"]:
    print(path)
    runs = {}
    for name, _, failures, notes, _ in bench.trial(JUDGE, os.path.join(HERE, path), True, 40, seed=seed):
        runs.setdefault(name, []).append((failures, [t for t, x in notes if x == END]))
    for name, all_ in runs.items():
        right = sum(not f for f, _ in all_)
        ms = sorted(t[0] / 1e6 for _, t in all_ if t) or [0]
        ok &= right == 40
        print(f"    {name:<15} {right} of 40 right, {ms[0]:.0f} to {ms[-1]:.0f} ms on the wires, half of them under {ms[len(ms) // 2]:.0f} ms")
        for f, _ in all_:
            if f:
                print("        ", f[0][1])
                break

refused = 0
files = sorted(glob.glob(os.path.join(HERE, "wrong", "*.py")))
for path in files:
    bad = {}
    first, why, stopped = None, "", False
    for name, i, failures, _, _ in bench.trial(JUDGE, path, True, 10, seed=seed):
        if failures:
            bad[name] = bad.get(name, 0) + 1
            stopped |= "the judge or the reference stopped" in failures[0][1]          # a crash of the copy is no proof
            if first is None or i < first:
                first, why = i, f"{name}: {failures[0][1]}"
    good = first is not None and not stopped
    refused += good
    print(f"{os.path.basename(path)[:-3]:<36} " + (f"refused {'(CRASH) ' if stopped else ''}in run {first + 1}; " if bad else "ACCEPTED  ")
          + ", ".join(f"{n} {k}/10" for n, k in bad.items()))
    if why:
        print(f"      {why}")
print(f"{refused} of {len(files)} wrong devices refused within 10 runs")
ok &= refused == len(files)
print("PASS" if ok else "FAIL")
sys.exit(not ok)
