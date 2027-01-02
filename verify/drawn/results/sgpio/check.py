"""Shows that the judge accepts the reference in every run and refuses every device of wrong/ within ten runs.

    python check.py [--seed TEXT] [--runs 40]"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench

p = argparse.ArgumentParser()
p.add_argument("--seed", default="practice"), p.add_argument("--runs", type=int, default=40), p.add_argument("--jobs", type=int, default=4)
a = p.parse_args()
judge, good = os.path.join(HERE, "judge.py"), True
names = list(bench.load_module(judge).SCENARIOS)


def count(device, runs):
    """{scenario: failed runs}, and the first message of a failure"""
    res = bench.trial(judge, device, True, runs, 0, a.seed, None, a.jobs)
    failed = {n: sum(bool(f) for m, _, f, _, _ in res if m == n) for n in names}
    # a message of the judge, not of a device that broke down
    crash = [f[0][1] for _, _, f, _, _ in res if f and "the judge or the reference stopped" in f[0][1]]
    return failed, next((f[0][1] for _, _, f, _, _ in res if f), ""), crash


failed, why, _ = count(os.path.join(HERE, "reference.py"), a.runs)
for n in names:
    print(f"reference, {n}: {a.runs - failed[n]} of {a.runs} runs right")
good &= not any(failed.values())
if why:
    print("   ", why)
print(f"\nrefused runs of 10: {', '.join(names)}")
wrong = sorted(f for f in os.listdir(os.path.join(HERE, "wrong")) if f.endswith(".py"))
refused = 0
for f in wrong:
    failed, why, crash = count(os.path.join(HERE, "wrong", f), 10)
    ok = any(failed.values()) and not crash
    refused += ok
    print(f"{'ok ' if ok else 'BAD'} {f[:-3]:26} {' '.join(f'{failed[n]:2}' for n in names)}   {(crash or [why])[0]}")
good &= refused == len(wrong)
print(f"\n{refused} of {len(wrong)} wrong devices refused\n{'PASS' if good else 'FAIL'}")
sys.exit(not good)
