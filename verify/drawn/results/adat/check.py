"""Shows that judge.py accepts reference.py in 40 of 40 runs of each scenario, and refuses each device in wrong/ within 10 runs of each scenario.

    python check.py [--seed TEXT] [-v]        -v: the first complaint about each wrong device"""

import argparse
import os
import sys

import bench

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("--seed", default="practice"), p.add_argument("-v", action="store_true")
    a = p.parse_args()
    judge = os.path.join(HERE, "judge.py")
    names = list(bench.load_module(judge).SCENARIOS)
    good = True

    res = bench.trial(judge, os.path.join(HERE, "reference.py"), True, 40, seed=a.seed)
    print("reference.py, right runs")
    for n in names:
        right = sum(not r[2] for r in res if r[0] == n)
        good &= right == 40
        print(f"    {n}: {right} of 40")

    print("\nwrong/, refused runs of 10: " + " | ".join(names))
    files = sorted(f for f in os.listdir(os.path.join(HERE, "wrong")) if f.endswith(".py"))
    caught = 0
    for f in files:
        res = bench.trial(judge, os.path.join(HERE, "wrong", f), True, 10, seed=a.seed)
        refused = [sum(bool(r[2]) for r in res if r[0] == n) for n in names]
        crash = [r for r in res if any("the judge or the reference stopped" in why for _, why in r[2])]
        ok = any(refused) and not crash
        caught += ok
        print(f"    {f[:-3]:<24}" + " | ".join(f"{x:2}" for x in refused) + ("" if ok else "   <-- CRASHED" if crash else "   <-- NOT REFUSED"))
        if a.v:
            print("        " + next((r[2][0][1] for r in res if r[2]), "no complaint")[:400])
    print(f"\n{caught} of {len(files)} wrong devices refused")
    good &= caught == len(files) >= 10
    print("PASS" if good else "FAIL")
    return not good


if __name__ == "__main__":
    sys.exit(main())
