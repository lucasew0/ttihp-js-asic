"""Judges every program in results/ and compares with what results/ID/verdict.json says.

    python judge_all.py                     all of them, 40 runs of each scenario
    python judge_all.py ID [ID ...]         only these
    python judge_all.py --write ID          write the verdict down

A folder results/ID has the page for the programmer (TASK.md), the judge, and the programs as they were handed in: try1, try2, ... The random numbers come from drand's value, the name and the number
of the try. Needs Verilator 5; about a minute for each protocol."""

import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench  # noqa: E402

RUNS = 40


def judge(name):
    d = os.path.join(HERE, "results", name)
    seed = hashlib.sha256(bytes.fromhex(json.load(open(os.path.join(HERE, "drawn.json")))["signature"])).hexdigest()
    out = {}
    for t in sorted(x for x in os.listdir(d) if x.startswith("try")):
        res = bench.trial(os.path.join(d, "judge.py"), os.path.join(d, t, "solution.py"), runs=RUNS, seed=f"{seed} {name} {t}", jobs=os.cpu_count())
        right = {}
        for scenario, _, failures, _, _ in res:
            r = right.setdefault(scenario, [0, 0])
            r[0] += not failures
            r[1] += 1
        out[t] = {"right": sum(r[0] for r in right.values()), "runs": sum(r[1] for r in right.values()), "scenarios": right}
    return out


def main():
    a = sys.argv[1:]
    names = [x for x in a if x != "--write"] or sorted(os.listdir(os.path.join(HERE, "results")))
    bad = 0
    for name in names:
        if not os.path.exists(os.path.join(HERE, "results", name, "judge.py")):
            continue
        got, path = judge(name), os.path.join(HERE, "results", name, "verdict.json")
        if "--write" in a:
            json.dump(got, open(path, "w"), indent=1)
        want = json.load(open(path)) if os.path.exists(path) else None
        same = want is None or want == got
        bad += not same
        print(f"{name:16}", "  ".join(f"{t}: {r['right']} of {r['runs']}" for t, r in got.items()), "" if same else "  NOT what verdict.json says", flush=True)
    sys.exit(bad)


if __name__ == "__main__":
    main()
