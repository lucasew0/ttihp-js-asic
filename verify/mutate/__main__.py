"""python -m mutate [--src DIR] [--v01] [--count N] [--seed S] [--layers a,b] [--jobs N] [--out FILE]

Break the chip in N small ways, one at a time, and see which layer of checks notices each. Results are
added to FILE as they come, so a run can be stopped and continued. `--report` only prints the table.

The proofs decide which changes matter: a change after which every block still equals the golden model
is no change at all. A change that the proofs accept and a test refuses would be a hole in the proofs,
and the report says so."""

import argparse
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from mutate.mutants import Mutant, mutants

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.dirname(HERE)
FILES = ("project.v", "braavos_bit_engine.v", "braavos_fifo.v", "braavos_byte_engine.v", "braavos_crc.v",
         "braavos_host_spi.v", "braavos_store.v")
# Which proofs speak about which file. The program store is made of latches, which the proofs do not cover.
PROOFS = {"project.v": ("top level", "open-drain"), "braavos_bit_engine.v": ("bit-engine", "round trip"),
          "braavos_fifo.v": ("FIFO",), "braavos_byte_engine.v": ("byte-engine",), "braavos_crc.v": ("CRC",),
          "braavos_host_spi.v": ("host port",), "braavos_store.v": ()}
TITLES = {"first8": "The chip's first 8 tests", "protocols": "Protocol tests (USB, CAN, Ethernet, JTAG, SWD, PS/2)",
          "cores": "Cores written by others", "fuzz": "Fuzzing against the golden model", "proofs": "Proofs"}


def watch(cmd, cwd, env, failed, limit):
    """Run a command until it ends or prints a line that matches `failed`. Returns "killed" or "passed"."""
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    timer = time.time() + limit
    result, tail = None, []
    os.set_blocking(p.stdout.fileno(), False)
    rest = ""
    while result is None:
        part = p.stdout.read()
        if part:
            rest += part.decode(errors="replace")
            *lines, rest = rest.split("\n")
            tail = (tail + lines)[-5:]
            if any(re.search(failed, x) for x in lines):
                result = "killed"
        elif p.poll() is not None:
            result = "passed" if p.returncode == 0 else "killed"
        elif time.time() > timer:
            result = "killed"                                   # it hangs
        else:
            time.sleep(0.1)
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    p.wait()
    return result, " / ".join(tail)[-300:]


class Layers:
    def __init__(self, a):
        self.v01, self.root = a.v01, os.path.dirname(os.path.abspath(a.src))

    def env(self, d):
        e = dict(os.environ, VERIFY_SRC=os.path.join(d, "src"), VERIFY_OPT="-O0", PYTHONDONTWRITEBYTECODE="1",
                 PYTHONPATH="")
        if self.v01:
            e["VERIFY_V01"] = "1"
        return e

    def cocotb(self, d, modules, limit):
        return watch(["make", "-s", "SIM_BUILD=build_" + modules[:8], "COCOTB_RESULTS_FILE=" + modules[:8] + ".xml",
                      "COCOTB_TEST_MODULES=" + modules], os.path.join(d, "test"), dict(self.env(d), PWD=os.path.join(d, "test")), r"\bFAIL\s\s|rror: ", limit)

    def first8(self, d, m):
        return self.cocotb(d, "test", 90)

    def protocols(self, d, m):
        for modules in ("test_jtag,test_swd,test_ps2", "test_can", "test_usb_ls", "test_eth10"):
            r = self.cocotb(d, modules, 900)
            if r[0] == "killed":
                break
        return r

    def pytest(self, d, what, limit):
        return watch([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *what], VERIFY, self.env(d),
                     r"^FAILED|^ERROR", limit)

    def cores(self, d, m):
        return self.pytest(d, ["cores"], 300)

    def fuzz(self, d, m):
        order = ("test_memories", "test_chip") if m.file == "braavos_store.v" else \
            ("test_bit_engine", "test_chip", "test_memories") if "bit_engine" in m.file or "fifo" in m.file else ("test_chip", "test_memories")
        for t in order:
            r = self.pytest(d, ["fuzz", "-k", t], 600)
            if r[0] == "killed":
                break
        return r

    def proofs(self, d, m):
        r = ("not covered", "")
        for only in PROOFS[m.file]:
            r = watch([sys.executable, "-m", "prove", "--src", os.path.join(d, "src"), "--only", only, "--jobs", "1"]
                      + ["--v01"] * self.v01, VERIFY, self.env(d), r"^FAILED|rror", 1500)
            if r[0] == "killed":
                break
        return r


def pick(src, count, seed):
    """A sample that gives each file its share of the possible changes, and at least 5 each."""
    rng = random.Random(seed)
    every = {f: mutants(f, open(os.path.join(src, f)).read()) for f in FILES}
    total = sum(map(len, every.values()))
    out = []
    for f, ms in every.items():
        n = min(len(ms), max(5, round(count * len(ms) / total)))
        out += rng.sample(ms, n)
    rng.shuffle(out)
    return out, total


def report(rows, total):
    layers = [n for n in TITLES if any(n in r["layers"] for r in rows)]
    real = [r for r in rows if r["layers"].get("proofs", [""])[0] != "passed" or
            any(v[0] == "killed" for v in r["layers"].values())]
    print(f"{len(rows)} changes tried out of {total} possible; {len(rows) - len(real)} proved to change nothing\n")
    print("| Checks | Caught | Of | Score |\n|---|---|---|---|")
    for n in layers:
        seen = [r for r in real if r["layers"].get(n, ["not covered"])[0] != "not covered"]
        k = sum(r["layers"][n][0] == "killed" for r in seen)
        if seen:
            print(f"| {TITLES[n]} | {k} | {len(seen)} | {100 * k / len(seen):.0f} % |")
    for title, bad in (("Accepted by the proofs, refused by a test: a hole in the proofs", [
            r for r in real if r["layers"].get("proofs", [""])[0] == "passed"]),
            ("Caught by nothing", [r for r in real if not any(v[0] == "killed" for v in r["layers"].values())]),
            ("Proved to change nothing", [r for r in rows if r not in real])):
        print(f"\n{title}: {len(bad)}")
        for r in bad:
            by = [n for n, v in r["layers"].items() if v[0] == "killed"]
            print(f"  {r['file']}:{r['line']} [{r['kind']}] {r['was']}  ->  {r['now']}" + (f"   ({', '.join(by)})" if by else ""))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=os.path.join(VERIFY, "..", "src"))
    p.add_argument("--v01", action="store_true")
    p.add_argument("--count", type=int, default=200)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--layers", default="first8,cores,fuzz,proofs")
    p.add_argument("--jobs", type=int, default=os.cpu_count())
    p.add_argument("--out", default=os.path.join(HERE, "results.json"))
    p.add_argument("--report", action="store_true")
    a = p.parse_args()
    chosen, total = pick(a.src, a.count, a.seed)
    rows = json.load(open(a.out)) if os.path.exists(a.out) else []
    if a.report:
        return report(rows, total)
    known = {(r["file"], r["start"], r["now"]): r for r in rows}
    layers, run = a.layers.split(","), Layers(a)
    root = run.root

    def save():
        with open(a.out + ".new", "w") as f:
            json.dump(rows, f, indent=1)
        os.replace(a.out + ".new", a.out)

    def one(m):
        text = open(os.path.join(a.src, m.file)).read()
        was, now = m.show(text)
        row = known.get((m.file, m.start, now))
        if row is None:
            row = dict(file=m.file, line=m.line, start=m.start, kind=m.kind, was=was, now=now, layers={})
            rows.append(row)
        todo = [n for n in layers if n not in row["layers"]]
        if not todo:
            return
        d = tempfile.mkdtemp(prefix="mutant-")
        try:
            for part in ("src", "sw", "test"):
                shutil.copytree(os.path.join(root, part), os.path.join(d, part),
                                ignore=shutil.ignore_patterns("sim_build", "__pycache__", "*.fst", "*.xml", "sb_*"))
            tb = os.path.join(d, "test", "tb.v")
            bench = re.sub(r"\$dump(file|vars)\s*\([^;]*;", "", open(tb).read())       # no waveforms: twice as fast
            open(tb, "w").write(bench)
            open(os.path.join(d, "src", m.file), "w").write(m.apply(text))
            for n in todo:
                t = time.time()
                r = getattr(run, n)(d, m)
                row["layers"][n] = [*r, round(time.time() - t)]
                save()
            print(f"{len([r for r in rows if all(n in r['layers'] for n in layers)])}/{len(chosen)} {m.file}:{m.line} [{m.kind}] " +
                  " ".join(f"{n}={v[0]}({v[2]}s)" for n, v in row["layers"].items()), flush=True)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    with ThreadPoolExecutor(a.jobs) as pool:
        if not rows:                                            # the chip as it is must pass everything
            list(pool.map(one, [Mutant(f, 1, 0, 0, "", "control") for f in ("project.v", "braavos_bit_engine.v")]))
            if bad := [n for r in rows for n, v in r["layers"].items() if v[0] == "killed"]:
                sys.exit(f"the unchanged chip fails: {bad} {rows}")
            rows.clear()
        list(pool.map(one, chosen))
    report(rows, total)


if __name__ == "__main__":
    main()
