"""Shows that the judge accepts the reference and refuses every device in wrong/.

    python check.py            40 runs of each scenario for the reference, 10 for each wrong device"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench  # noqa: E402

JUDGE = os.path.join(HERE, "judge.py")


def tally(device, runs, seed):
    res = bench.trial(JUDGE, device, reference=True, runs=runs, seed=seed)
    out = {}
    for name, _, failures, _, _ in res:
        out.setdefault(name, []).append(failures)
    return out


def main():
    ok = True
    print("reference, runs accepted:")
    for name, runs in tally(os.path.join(HERE, "reference.py"), 40, "check").items():
        good = sum(not f for f in runs)
        ok &= good == len(runs)
        print(f"    {name}: {good} of {len(runs)}")
    wrong = sorted(f for f in os.listdir(os.path.join(HERE, "wrong")) if f.endswith(".py"))
    print("wrong devices, runs refused of 10 in each scenario:")
    names = list(bench.load_module(JUDGE).SCENARIOS)
    print("    " + " | ".join(names))
    refused = 0
    for f in wrong:
        res = tally(os.path.join(HERE, "wrong", f), 10, "check")
        counts = [sum(bool(x) for x in res[n]) for n in names]
        refused += any(counts)
        ok &= any(counts)
        crash = [w for n in names for x in res[n] for _, w in x if "stopped:" in w]
        ok &= not crash
        print(f"    {f[:-3]:32} " + " ".join(f"{c:3}" for c in counts) + ("" if any(counts) else "   NOT REFUSED"))
        why = next((x[0][1] for n in names for x in res[n] if x), "")
        print(f"        {why[:230]}" + (f"\n        PROGRAM ERROR: {crash[0]}" if crash else ""))
    print(f"{refused} of {len(wrong)} wrong devices refused")
    print("PASS" if ok else "FAIL")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
