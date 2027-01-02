"""python check.py: the reference has to pass 40 of 40 runs of every scenario, and every device in wrong/ has to fail within 10 runs."""
import os
import sys

import bench

HERE = os.path.dirname(os.path.abspath(__file__))
JUDGE = os.path.join(HERE, "judge.py")


def main():
    good, names = True, list(bench.load_module(JUDGE).SCENARIOS)
    right = dict.fromkeys(names, 0)
    for name, _, failures, _, _ in bench.trial(JUDGE, os.path.join(HERE, "reference.py"), True, runs=40, seed="check"):
        right[name] += not failures
        if failures:
            print("    reference refused:", name, failures[0])
    for name, n in right.items():
        print(f"reference, {name}: {n} of 40 right")
        good &= n == 40
    print("\nwrong devices: refused runs of 10 in " + ", ".join(names))
    for file in sorted(os.listdir(os.path.join(HERE, "wrong"))):
        if not file.endswith(".py"):
            continue
        bad, why = dict.fromkeys(names, 0), None
        for name, _, failures, _, _ in bench.trial(JUDGE, os.path.join(HERE, "wrong", file), True, runs=10, seed="check"):
            bad[name] += bool(failures)
            why = why or failures and failures[0][1]
            if failures and "the judge or the reference stopped" in failures[0][1]:
                good = False
                print("    BROKEN:", failures[0][1])
        print(f"{file[:-3]:26} " + " ".join(f"{n:2}" for n in bad.values()) + ("   " if any(bad.values()) else "   NOT REFUSED ") + str(why or "")[:150])
        good &= any(bad.values())
    print("\nGOOD" if good else "\nNOT GOOD")
    return not good


if __name__ == "__main__":
    sys.exit(main())
