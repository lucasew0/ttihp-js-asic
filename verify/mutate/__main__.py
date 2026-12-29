"""python -m mutate [DESIGN.toml] [--src DIR] [--v01] [--count N] [--seed S] [--layers a,b] [--jobs N] [--out FILE]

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
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor

from mutate.mutants import Mutant, mutants

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.dirname(HERE)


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
            result = "killed"                                   # it hangs, if `limit` is well above the usual time
            tail.append(f"still running after {limit} s")
        else:
            time.sleep(0.1)
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    p.wait()
    return result, " / ".join(tail)[-300:]


class Design:
    """A chip and its checks, from a .toml file such as braavos.toml."""

    def __init__(self, path, src=None, v01=False):
        with open(path, "rb") as f:
            c = tomllib.load(f)
        self.src = os.path.abspath(src or os.path.join(os.path.dirname(os.path.abspath(path)), c["src"]))
        self.root, self.files, self.layers, self.oracle = os.path.dirname(self.src), c["files"], c["layers"], c.get("oracle")
        self.copy, self.extra = c["copy"], ["--v01"] * v01
        self.v01 = v01

    def run(self, name, d, file):
        """Every command of a layer that speaks about `file`, until one of them objects."""
        layer, r = self.layers[name], ("not covered", "")
        words = dict(dir=d, verify=VERIFY, python=sys.executable)
        env = dict(os.environ, VERIFY_SRC=os.path.join(d, "src"), VERIFY_OPT="-O0", FUZZ_FIRST="1", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH="", **({"VERIFY_V01": "1"} if self.v01 else {}))
        commands = layer.get("only", {}).get(file)
        if commands is None:
            commands = layer.get("commands", [])
        cwd = layer["cwd"].format(**words)
        for c in commands:
            cmd = [x.format(**words) for x in shlex.split(layer.get("prefix", "") + " " + c)] + self.extra * layer.get("v01", False)
            r = watch(cmd, cwd, dict(env, PWD=cwd), layer["failed"], layer["limit"])
            if r[0] == "killed":
                break
        return r


def pick(design, count, seed):
    """A sample that gives each file its share of the possible changes, and at least 5 each."""
    rng = random.Random(seed)
    every = {f: mutants(f, open(os.path.join(design.src, f)).read()) for f in design.files}
    total = sum(map(len, every.values()))
    out = []
    for f, ms in every.items():
        n = min(len(ms), max(5, round(count * len(ms) / total)))
        out += rng.sample(ms, n)
    rng.shuffle(out)
    return out, total


def report(rows, total, design):
    layers = [n for n in design.layers if any(n in r["layers"] for r in rows)]
    real = [r for r in rows if r["layers"].get(design.oracle, [""])[0] != "passed" or
            any(v[0] == "killed" for v in r["layers"].values())]
    print(f"{len(rows)} changes tried out of {total} possible; {len(rows) - len(real)} proved to change nothing\n")
    print("| Checks | Caught | Of | Score |\n|---|---|---|---|")
    for n in layers:
        seen = [r for r in real if r["layers"].get(n, ["not covered"])[0] != "not covered"]
        k = sum(r["layers"][n][0] == "killed" for r in seen)
        if seen:
            print(f"| {design.layers[n]['title']} | {k} | {len(seen)} | {100 * k / len(seen):.0f} % |")
    for title, bad in (("Accepted by the proofs, refused by a test: a hole in the proofs", [
            r for r in real if r["layers"].get(design.oracle, [""])[0] == "passed"]),
            ("Caught by nothing", [r for r in real if not any(v[0] == "killed" for v in r["layers"].values())]),
            ("Proved to change nothing", [r for r in rows if r not in real])):
        print(f"\n{title}: {len(bad)}")
        for r in bad:
            by = [n for n, v in r["layers"].items() if v[0] == "killed"]
            print(f"  {r['file']}:{r['line']} [{r['kind']}] {r['was']}  ->  {r['now']}" + (f"   ({', '.join(by)})" if by else ""))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("design", nargs="?", default=os.path.join(HERE, "braavos.toml"), help="which chip and which checks (.toml)")
    p.add_argument("--src", help="another version of the same chip")
    p.add_argument("--v01", action="store_true")
    p.add_argument("--count", type=int, default=200)
    p.add_argument("--limit", type=int, help="try only the first of them, which are as random as the rest")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--layers", help="only these, separated by commas")
    p.add_argument("--until-caught", action="store_true", help="a change that one layer has caught is not shown to the next")
    p.add_argument("--jobs", type=int, default=os.cpu_count())
    p.add_argument("--out", default=os.path.join(HERE, "results.json"))
    p.add_argument("--report", action="store_true")
    a = p.parse_args()
    design = Design(a.design, a.src, a.v01)
    chosen, total = pick(design, a.count, a.seed)
    chosen = chosen[:a.limit]
    rows = json.load(open(a.out)) if os.path.exists(a.out) else []
    if a.report:
        mine = {(m.file, m.start, m.kind) for m in chosen}
        rows = [r for r in rows if (r["file"], r["start"], r["kind"]) in mine]
        return report(rows, total, design)
    known = {(r["file"], r["start"], r["now"]): r for r in rows}
    layers = a.layers.split(",") if a.layers else [n for n, v in design.layers.items() if not v.get("optional")]

    def save():
        with open(a.out + ".new", "w") as f:
            json.dump(rows, f, indent=1)
        os.replace(a.out + ".new", a.out)

    def one(m):
        text = open(os.path.join(design.src, m.file)).read()
        was, now = m.show(text)
        row = known.get((m.file, m.start, now))
        if row is None:
            row = dict(file=m.file, line=m.line, start=m.start, kind=m.kind, was=was, now=now, layers={})
            rows.append(row)
        caught = lambda: a.until_caught and any(v[0] == "killed" for v in row["layers"].values())
        todo = [n for n in layers if n not in row["layers"] and not caught()]
        if not todo:
            return
        d = tempfile.mkdtemp(prefix="mutant-")
        try:
            for part in design.copy:
                shutil.copytree(os.path.join(design.root, part), os.path.join(d, part),
                                ignore=shutil.ignore_patterns("sim_build", "__pycache__", "*.fst", "*.xml", "sb_*"))
            tb = os.path.join(d, "test", "tb.v")
            bench = re.sub(r"\$dump(file|vars)\s*\([^;]*;", "", open(tb).read())       # no waveforms: twice as fast
            open(tb, "w").write(bench)
            open(os.path.join(d, "src", m.file), "w").write(m.apply(text))
            for n in todo:
                t = time.time()
                r = design.run(n, d, m.file)
                row["layers"][n] = [*r, round(time.time() - t)]
                save()
                if caught():
                    break
            print(f"{len([r for r in rows if caught() or all(n in r['layers'] for n in layers)])}/{len(chosen)} {m.file}:{m.line} [{m.kind}] " +
                  " ".join(f"{n}={v[0]}({v[2]}s)" for n, v in row["layers"].items()), flush=True)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    with ThreadPoolExecutor(a.jobs) as pool:
        if not rows and not os.environ.get("NO_CONTROL"):                                            # the chip as it is must pass everything
            list(pool.map(one, [Mutant(f, 1, 0, 0, "", "control") for f in design.files]))
            if bad := [n for r in rows for n, v in r["layers"].items() if v[0] == "killed"]:
                sys.exit(f"the unchanged chip fails: {bad} {rows}")
            rows.clear()
        list(pool.map(one, chosen))
    report(rows, total, design)


if __name__ == "__main__":
    main()
