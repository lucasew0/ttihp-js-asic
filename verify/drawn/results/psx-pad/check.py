"""Shows that the judge accepts the reference in every run and refuses each device in wrong/ within 10 runs.

    python check.py [RUNS of the reference, 40]"""

import os
import sys

import bench

HERE = os.path.dirname(os.path.abspath(__file__))
JUDGE = os.path.join(HERE, "judge.py")


def main():
    runs, ok, longest = int(sys.argv[1]) if len(sys.argv) > 1 else 40, True, 0
    res = bench.trial(JUDGE, os.path.join(HERE, "reference.py"), True, runs, seed="check")
    names = list(dict.fromkeys(r[0] for r in res))
    print("reference.py")
    for n in names:
        mine = [r for r in res if r[0] == n]
        good = sum(not r[2] for r in mine)
        ok &= good == runs
        print(f"    {n}: accepted in {good} of {runs} runs")
        for r in [r for r in mine if r[2]][:3]:
            print(f"        run {r[1]}: {r[2][0][1]}")
    print("wrong/: of 10 runs of every scenario, how many are refused")
    wrong = sorted(f for f in os.listdir(os.path.join(HERE, "wrong")) if f.endswith(".py"))
    caught = 0
    for f in wrong:
        res = bench.trial(JUDGE, os.path.join(HERE, "wrong", f), True, 10, seed="check")
        by = [sum(bool(r[2]) for r in res if r[0] == n) for n in names]
        why = next((r[2][0][1] for r in res if r[2]), "NOT REFUSED")
        crash = any("stopped" in x[1] for r in res for x in r[2])       # a device that crashes proves nothing
        caught += any(by) and not crash
        print(f"    {f:32} {' '.join(f'{b:2}' for b in by)}   {'CRASH: ' if crash else ''}{why}")
    ok &= caught == len(wrong)
    print(f"{caught} of {len(wrong)} wrong devices refused")
    print("PASS" if ok else "FAIL")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
