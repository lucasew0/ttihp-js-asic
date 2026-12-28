"""python -m judges [--only can,ps2] [--jobs N] [--chip] [--out FILE]

Who checks the judges? The models in test/protocols decide whether the chip sends and receives right. This plants one slip after
the other (slips.py) in them and runs the judges' own tests (test/test_models.py). With --chip the slips that these do not
notice go on to the chip's tests of that protocol, on the sound chip. What nobody notices is listed: either it changes nothing, or
it is a check that cannot fail."""

import argparse
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from judges.slips import slips

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
JUDGES = ("can", "eth10", "jtag", "line", "ps2", "swd", "usb_ls")
WHICH = {"eth10": "eth or fcs or published", "usb_ls": "usb or published", "can": "can or published or corpus", "line": "test"}


def models(folder, name, limit=8):
    """Do the judges' own tests notice?"""
    cmd = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "test_models.py", "-k", WHICH.get(name, name) + " or standards"]
    try:
        r = subprocess.run(cmd, cwd=os.path.join(folder, "test"), capture_output=True, text=True, timeout=limit,
                           preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30)))   # some slips fill the memory
    except subprocess.TimeoutExpired:
        return "hangs"
    return "" if r.returncode == 0 else ([x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR"))] or ["?"])[0][:200]


def chip(folder, name, limit=900):
    """Do the chip's tests of this protocol notice?"""
    test = os.path.join(folder, "test")
    # the Makefile finds src through $PWD
    cmd = ["make", f"COCOTB_TEST_MODULES=test_{name}", "WAVES=0"]
    results = os.path.join(test, "results.xml")
    if os.path.exists(results):
        os.remove(results)
    try:
        subprocess.run(cmd, cwd=test, capture_output=True, text=True, timeout=limit, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PWD=test))
    except subprocess.TimeoutExpired:
        return "hangs"
    if not os.path.exists(results):
        return "does not start"
    with open(results) as f:
        text = f.read()
    return "test fails" if "<failure" in text or "<error" in text else ""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--only", default=",".join(JUDGES))
    p.add_argument("--jobs", type=int, default=os.cpu_count())
    p.add_argument("--chip", action="store_true")
    p.add_argument("--out", default="judges.json")
    a = p.parse_args()
    rows = []
    if os.path.exists(a.out):
        with open(a.out) as f:
            rows = json.load(f)
    known = {(r["judge"], r["n"]): r for r in rows}
    lock, spot = threading.Lock(), threading.local()
    with tempfile.TemporaryDirectory() as top, ThreadPoolExecutor(a.jobs) as pool:
        def folder():
            if not hasattr(spot, "dir"):
                spot.dir = tempfile.mkdtemp(dir=top)
                for d in ("src", "sw", "test"):
                    shutil.copytree(os.path.join(ROOT, d), os.path.join(spot.dir, d), ignore=shutil.ignore_patterns("sim_build", "__pycache__", "*.fst"))
            return spot.dir

        def one(job):
            name, n, s = job
            r = known.get((name, n))
            if r is None:
                r = dict(judge=name, n=n, line=s.line, kind=s.kind, was=s.was, now=s.now)
            if "models" in r and (r["models"] or not a.chip or "chip" in r):
                return
            path = os.path.join(folder(), "test", "protocols", name + ".py")
            with open(path) as f:
                sound = f.read()
            try:
                with open(path, "w") as f:
                    f.write(s.apply())
                if "models" not in r:
                    r["models"] = models(spot.dir, name)
                if a.chip and not r["models"] and name != "line":
                    r["chip"] = chip(spot.dir, name)
            finally:
                with open(path, "w") as f:
                    f.write(sound)
            with lock:
                known[name, n] = r
                with open(a.out + ".new", "w") as f:
                    json.dump(sorted(known.values(), key=lambda r: (r["judge"], r["n"])), f, indent=0)
                os.replace(a.out + ".new", a.out)

        jobs = []
        for name in a.only.split(","):
            with open(os.path.join(ROOT, "test", "protocols", name + ".py")) as f:
                jobs += [(name, n, s) for n, s in enumerate(slips(f.read()))]
        list(pool.map(one, jobs))
    rows = sorted(known.values(), key=lambda r: (r["judge"], r["n"]))
    print("| judge | slips | noticed by its own tests | then by the chip's tests | by nobody |\n|---|---|---|---|---|")
    for name, total in Counter(r["judge"] for r in rows).items():
        mine = [r for r in rows if r["judge"] == name]
        own, late = sum(bool(r["models"]) for r in mine), sum(bool(r.get("chip")) for r in mine)
        print(f"| {name} | {total} | {own} | {late if a.chip else ''} | {total - own - late} |")
    for r in rows:
        if not r["models"] and not r.get("chip"):
            print(f"{r['judge']}:{r['line']} [{r['kind']}] {r['was'][:90]}  ->  {r['now'][:90]}")


if __name__ == "__main__":
    main()
