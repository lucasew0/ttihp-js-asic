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
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor

from mutate.mutants import Mutant, mutants

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.dirname(HERE)


def watch(cmd, cwd, env, failed, limit):
    """Run a command until it ends or prints a line that matches `failed`. Returns "killed" or "passed", or "crashed",
    "undecided" or "time limit" when no check has spoken: none of them counts as noticing the change."""
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    timer = time.time() + limit
    result, tail, seen, said = None, [], [], []          # said: the line that gave the change away
    os.set_blocking(p.stdout.fileno(), False)
    rest = ""
    while result is None:
        part = p.stdout.read()
        if part:
            rest += part.decode(errors="replace")
            *lines, rest = rest.split("\n")
            tail = (tail + lines)[-5:]
            seen += [x for x in lines if x.startswith("UNDECIDED")]
            if said := [x for x in lines if re.search(failed, x)]:
                result = "killed"
        elif p.poll() is not None:
            result = "passed" if p.returncode == 0 else "undecided" if seen else "crashed"
            if said := [x for x in rest.split("\n") if re.search(failed, x)]:
                result = "killed"
        elif time.time() > timer:
            result = "time limit"
            tail.append(f"still running after {limit} s")
        else:
            time.sleep(0.1)
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    p.wait()
    return result, said[0].strip()[:200] + " <- " + " / ".join(tail)[-300:] if said else " / ".join(tail)[-300:]


class Design:
    """A chip and its checks, from a .toml file such as braavos.toml."""

    def __init__(self, path, src=None, v01=False):
        with open(path, "rb") as f:
            c = tomllib.load(f)
        self.src = os.path.abspath(src or os.path.join(os.path.dirname(os.path.abspath(path)), c["src"]))
        self.root, self.files, self.layers, self.oracle = os.path.dirname(self.src), c["files"], c["layers"], c.get("oracle")
        self.copy, self.extra = c["copy"], ["--v01"] * v01
        self.v01 = v01
        self.skip = c.get("skip")           # lines that cannot matter, so that no time goes into them

    def run(self, name, d, file, done=0, passed=lambda n: None):
        """Every command of a layer that speaks about `file`, until one of them objects. The first `done` of them have passed
        before; `passed` hears about each further one."""
        layer, r = self.layers[name], ("not covered", "")
        words = dict(dir=d, verify=VERIFY, python=sys.executable)
        env = dict(os.environ, VERIFY_SRC=os.path.join(d, "src"), VERIFY_OPT="-O0", FUZZ_FIRST="1", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH="", **({"VERIFY_V01": "1"} if self.v01 else {}))
        commands = layer.get("only", {}).get(file)
        if commands is None:
            commands = layer.get("commands", [])
        cwd = layer["cwd"].format(**words)
        if commands and done:
            r = ("passed", "")
        soft = None
        for n, c in enumerate(commands[done:], done + 1):
            cmd = [x.format(**words) for x in shlex.split(layer.get("prefix", "") + " " + c)] + self.extra * layer.get("v01", False)
            now = watch(cmd, cwd, dict(env, PWD=cwd), layer["failed"], layer["limit"])
            if now[0] == "killed":
                return now
            if now[0] != "passed":                                      # says nothing about the change: the next one may
                soft = now
            r = ("passed", now[1])
            if soft is None:
                passed(n)
        return soft or r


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
            slow = sum(r["layers"][n][0] in ("crashed", "undecided", "time limit") for r in seen)
            print(f"| {design.layers[n]['title']} | {k}" + f" ({slow} more crashed, were left undecided or did not end in time)" * bool(slow) + f" | {len(seen)} | {100 * k / len(seen):.0f} % |")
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
    p.add_argument("--control", action="store_true", help="only try the unchanged chip, in the same way as a broken one, and keep the result in FILE")
    a = p.parse_args()
    design = Design(a.design, a.src, a.v01)
    chosen, total = pick(design, a.count, a.seed)
    chosen = chosen[:a.limit]
    if "PART" in os.environ:
        chosen = chosen[int(os.environ["PART"])::12]
    rows = json.load(open(a.out)) if os.path.exists(a.out) else []
    if a.report:
        mine = {(m.file, m.start, m.kind) for m in chosen}
        rows = [r for r in rows if (r["file"], r["start"], r["kind"]) in mine]
        return report(rows, total, design)
    known = {(r["file"], r["start"], r["now"]): r for r in rows}
    layers = a.layers.split(",") if a.layers else [n for n, v in design.layers.items() if not v.get("optional")]

    writing = threading.Lock()

    def save():
        with writing:
            while True:
                try:
                    text = json.dumps(rows, indent=1)
                    break
                except RuntimeError:                                # another worker has just added a result
                    continue
            with open(a.out + ".new", "w") as f:
                f.write(text)
            os.replace(a.out + ".new", a.out)

    def one(m):
        text = open(os.path.join(design.src, m.file)).read()
        was, now = m.show(text)
        if m.kind != "control" and design.skip and re.search(design.skip, was):
            return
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
                def passed(k):                                     # so that a run that is stopped goes on from here
                    row["part"] = [n, k]
                    save()
                r = design.run(n, d, m.file, row["part"][1] if row.get("part", [""])[0] == n else 0, passed)
                row.pop("part", None)
                row["layers"][n] = [*r, round(time.time() - t)]
                save()
                if caught():
                    break
            print(f"{len([r for r in rows if caught() or all(n in r['layers'] for n in layers)])}/{len(chosen)} {m.file}:{m.line} [{m.kind}] " +
                  " ".join(f"{n}={v[0]}({v[2]}s)" for n, v in row["layers"].items()), flush=True)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    with ThreadPoolExecutor(a.jobs) as pool:
        if a.control or not rows and not os.environ.get("NO_CONTROL"):      # the chip as it is must pass everything, in a copy just like the others
            list(pool.map(one, [Mutant(f, 1, 0, 0, "", "control") for f in design.files]))
            if bad := [n for r in rows for n, v in r["layers"].items() if v[0] not in ("passed", "not covered")]:
                sys.exit(f"the unchanged chip fails: {bad} {rows}")
            if a.control:
                return print("the unchanged chip passes:", {r["file"]: {n: v[0] for n, v in r["layers"].items()} for r in rows})
            rows.clear()
        list(pool.map(one, chosen))
    report(rows, total, design)


if __name__ == "__main__":
    main()
