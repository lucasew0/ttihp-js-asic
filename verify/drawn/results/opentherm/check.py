"""Shows that judge.py is fair and strict:  python check.py [--seeds 5]
The reference and the devices in right/ have to pass every run, each one in wrong/ has to fail within 10 runs of a scenario."""

import argparse
import glob
import os
import sys
import warnings

warnings.filterwarnings("ignore", "coroutine .* was never awaited")      # a run that fails early leaves some behind
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench

p = argparse.ArgumentParser(usage=__doc__)
p.add_argument("--seeds", type=int, default=5, help="so many times 10 runs for every wrong device, each with other random numbers")
a = p.parse_args()
judge, ok, jobs = os.path.join(HERE, "judge.py"), True, os.cpu_count() or 4


def trial(path, runs, seed="practice"):
    return bench.trial(judge, path, reference=True, runs=runs, seed=seed, jobs=jobs)


for path in [os.path.join(HERE, "reference.py")] + sorted(glob.glob(os.path.join(HERE, "right", "*.py"))):
    res, count, longest = trial(path, 40), {}, 0
    for name, i, failures, notes, _ in res:
        count[name] = count.get(name, 0) + (not failures)
        longest = max([longest] + [t for t, x in notes if x == "end of the run"])
        if failures:
            print(f"    {name}, run {i}: {failures[0][1]}")
    good = all(n == 40 for n in count.values())
    ok &= good
    print(f"{'right' if good else 'WRONG'}  {os.path.basename(path)}: " + ", ".join(f"{k} {v}/40" for k, v in count.items()) + f"; longest run {longest / 1e6:.1f} ms")

print()
wrong = sorted(glob.glob(os.path.join(HERE, "wrong", "*.py")))
caught = 0
for path in wrong:
    least, sample = None, None
    for s in range(a.seeds):
        failed, per = [], {}
        for name, i, failures, _, _ in trial(path, 10, "practice" if s == 0 else f"check {s}"):
            per[name] = per.get(name, 0) + bool(failures)
            if failures and "stopped:" in failures[0][1]:
                sys.exit(f"{path}: {failures[0][1]}")           # a crash proves nothing
            if failures and sample is None:
                sample = name, failures[0][1]
        most = max(per.values())
        total = sum(per.values())
        least = (total, per) if least is None or total < least[0] else least
    good = least[0] > 0
    caught += good
    ok &= good
    print(f"{'refused ' if good else 'ACCEPTED'}  {os.path.basename(path)[:-3]}: at least {least[0]} of 60 runs fail" + (f"; {sample[0]}: {sample[1]}" if sample else ""))
print(f"\n{caught} of {len(wrong)} wrong devices refused in each of {a.seeds} times 10 runs")
print("PASS" if ok else "FAIL")
sys.exit(not ok)
