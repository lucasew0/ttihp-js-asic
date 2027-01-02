"""python -m night --seconds 570 --log DIR: random tests that never repeat, in batches that survive a restart.

Four at once: whole chip and single engine beside the golden model, bad lines, the finished gates with a
random power-up state, and planted bugs. Every batch has a new seed. DIR/batches.jsonl gets one line per
batch, DIR/failures/ the output of each failed one. To repeat a batch: python -m night --again KIND SEED SCALE"""

import argparse
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time

from night import versions

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.dirname(HERE)
GATES = os.environ.get("NIGHT_GATES", "")

# kind: (tests, FUZZ_SCALE, examples in one batch, seconds it takes with four at once)
KINDS = {
    "chip": ("fuzz -k test_chip", 1.0, 150, 200),
    "engine": ("fuzz -k test_bit_engine", 8, 12000, 150),
    "lines": ("cores/test_hostile.py", 6, 1500, 100),
    "memories": ("fuzz -k test_memories", 4, 240, 100),
    "writers": ("fuzz -k test_two_writers", 10, 300, 100),
    "mailboxes": ("fuzz -k test_mailboxes", 2, 60, 60),
    "starts": ("fuzz -k test_start_stop", 3, 180, 100),
    "swaps": ("fuzz -k test_new_programs", 2, 200, 130),
    "gates": ("fuzz -k test_chip", 0.25, 37, 230),
    "dirty": ("fuzz -k test_dirty_start", 1, 6, 270),
}
# The same tests on other chips: (folder with the Verilog, folder with the tests and the model). The half-clock chip has those pins off,
# as model/ describes it. The combined chips have newer models, which know guards, feeder and undo; the learner stays off. flgtmodel is
# combined-undo-twins before it got flops at the pins. margin is that chip with its restart faults repaired.
CHIPS = {"half": ("half", None), "twins": ("undotwins", "undotwins"), "flgt": ("flgt", "flgtmodel"), "margin": ("margin", "margin")}
CHIPS = {c: v for c, v in CHIPS.items() if all(os.path.isdir(os.path.join(versions.ROOT, d)) for d in v if d)}
SAME = ("chip", "engine", "lines", "memories", "writers", "mailboxes", "starts", "swaps")
KINDS |= {f"{c}-{k}": KINDS[k] for c in CHIPS for k in SAME}
NEW = [c for c in CHIPS if c != "half"]
for c in NEW:                              # these chips and their model are slower
    KINDS |= {f"{c}-chip": ("fuzz -k test_chip", 0.5, 75, 200), f"{c}-writers": ("fuzz -k test_two_writers", 5, 150, 130),
              f"{c}-memories": ("fuzz -k test_memories", 2, 120, 130),
              f"{c}-mailboxes": ("fuzz -k test_mailboxes", 1, 30, 80), f"{c}-starts": ("fuzz -k test_start_stop", 1, 60, 100),
              f"{c}-swaps": ("fuzz -k test_new_programs", 1, 100, 160)}
KINDS |= {f"{c}-parts": ("fuzz -k test_parts", 1, 100, 170) for c in NEW}
KINDS |= {f"{c}-programs": ("fuzz -k test_calculations", 2, 800, 110) for c in NEW}
KINDS |= {f"{c}-restart": ("fuzz -k test_restart", 2, 400, 60) for c in NEW}
# Every other batch is one of the longer tests, most of them on the newest chips
ROUND = [k for other in [f"{c}-{k}" for k in (*SAME[1:], "programs", "restart") for c in CHIPS] + ["half-chip", *SAME[1:]] for k in (other, None)]
often = [k for k in ("margin-parts", "chip", "margin-chip", "flgt-chip", "margin-parts", "twins-parts", "margin-chip", "flgt-parts",
                     "margin-programs", "twins-chip") if k in KINDS]      # margin is the chip the team picked
ROUND = [often[i // 2 % len(often)] if k is None else k for i, k in enumerate(ROUND) if k is None or k in KINDS]
# NIGHT_FOCUS=margin: nearly all the time on one chip. NIGHT_LIGHT=twins,flgt: these get every eighth batch. Every other chip waits.
FOCUS, LIGHT = os.environ.get("NIGHT_FOCUS", ""), [c for c in os.environ.get("NIGHT_LIGHT", "").split(",") if c in CHIPS]
if FOCUS:
    long = [f"{FOCUS}-{k}" for k in (*SAME[1:], "programs", "restart")]
    main = [k for pair in zip(long, [f"{FOCUS}-parts", f"{FOCUS}-chip"] * len(long)) for k in pair]
    light = [f"{c}-{k}" for k in ("parts", "chip", *SAME[1:], "programs", "restart") for c in LIGHT]
    ROUND = [light[i // 8 % len(light)] if light and i % 8 == 7 else main[(i - i // 8 * bool(light)) % len(main)]
             for i in range(8 * max(len(light), len(main)))]
SLOTS = [tuple(ROUND), ("gates", "dirty"), ()]       # (): the other versions
if not versions.LIST:
    SLOTS.pop()


def command(kind, seed, scale):
    if "/" in kind:
        return versions.command(kind, seed)
    env = dict(os.environ, FUZZ_RANDOM="1", FUZZ_SCALE=str(scale))
    if kind in ("gates", "dirty"):
        env["VERIFY_GATES"] = GATES
    src, tests = CHIPS.get(kind.split("-")[0], (None, None))
    if src:
        env["VERIFY_SRC"] = os.path.join(versions.ROOT, src, "src")
    return [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--tb=short", f"--hypothesis-seed={seed}",
            *KINDS[kind][0].split()], env, os.path.join(versions.ROOT, tests, "verify") if tests else VERIFY


def version(cwd):
    """The commit of the chip under test. For the merged chip that is the last one that touched its Verilog."""
    src = [] if cwd != VERIFY and "merged" not in os.path.realpath(cwd) else ["--", os.path.join(os.path.dirname(VERIFY), "src")]
    if os.path.dirname(cwd) == versions.ROOT:
        src = ["--", "src"]
    return subprocess.run(["git", "log", "-1", "--format=%h", *src], cwd=cwd, capture_output=True, text=True).stdout.strip()


def stop(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    p.wait()


class Night:
    def __init__(self, log, seconds):
        self.log, self.end, self.lock = log, time.time() + seconds, threading.Lock()
        os.makedirs(os.path.join(log, "failures"), exist_ok=True)
        self.path = os.path.join(log, "batches.jsonl")
        old = [json.loads(x) for x in open(self.path)] if os.path.exists(self.path) else []
        self.seed = max([r["seed"] for r in old] + [1000])
        self.done = [r["kind"] for r in old]
        self.turns = 0                      # with a FOCUS every other suite is one of that chip
        self.last, self.times = {}, {}      # the seed of the last run of each, and how long each suite of another version takes
        for r in old:
            if "/" in r["kind"]:
                self.last[r["kind"]] = max(r["seed"], self.last.get(r["kind"], 0))
                if r["result"] != "cut":        # one that was cut may just have started late: it gets another turn
                    self.times[r["kind"]] = r["seconds"]
        self.commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=VERIFY, capture_output=True, text=True).stdout.strip()

    def note(self, **row):
        with self.lock, open(self.path, "a") as f:
            f.write(json.dumps(row) + "\n")

    def cost(self, kind):
        return KINDS[kind][3] if kind in KINDS else self.times.get(kind, 250)

    def slot(self, kinds):
        turn, others = sum(k in kinds for k in self.done), not kinds       # go on where the last call stopped
        while True:
            if others:                      # the suite that has waited longest, if it still fits
                kinds, turn = sorted(versions.LIST, key=lambda k: (self.turns % 2 != (k.split("/")[0] != FOCUS) if FOCUS else 0, self.last.get(k, 0))), 0
                self.turns += 1
            left = [k for k in kinds[turn % len(kinds):] + kinds[:turn % len(kinds)] if self.cost(k) * 1.1 < self.end - time.time()]
            if not left:
                return
            kind = left[0]
            turn += 1
            with self.lock:
                self.seed += 1
                seed = self.last[kind] = self.seed
            _, scale, examples, _ = KINDS.get(kind, (0, 1, 0, 0))
            cmd, env, cwd = command(kind, seed, scale)
            name = f"{kind.replace('/', '-').replace(':', '-')}-{seed}.txt"
            t, out, tmp = time.time(), os.path.join(self.log, "failures", name), f"/tmp/night-{name}"
            with open(tmp, "w") as f:
                p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    code = p.wait(max(1, self.end - time.time()))
                    result = "passed" if code == 0 else "FAILED"
                except subprocess.TimeoutExpired:
                    stop(p)
                    result = "cut"              # out of time; says nothing about the chip
            if "/" in kind and result == "passed":          # make ends well even if tests fail
                counts = re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", open(tmp).read())
                examples = int(counts[-1][1]) if counts else 0
                result = "passed" if counts and counts[-1][2] == "0" else "FAILED"
            if result == "FAILED":
                open(out, "w").write(f"python -m night --again {kind} {seed} {scale}\n\n" + open(tmp).read())
            os.remove(tmp)
            self.note(kind=kind, seed=seed, scale=scale, result=result, examples=examples, seconds=round(time.time() - t),
                      tests=self.commit, chip=version(os.path.join(versions.ROOT, CHIPS[kind.split("-")[0]][0]) if kind.split("-")[0] in CHIPS else cwd), at=time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()))
            if result == "FAILED":
                print("FAILED", kind, seed, flush=True)

    def planted(self, count, seed, layers):
        """Mutation testing goes on where it was stopped; it writes after every check. Then the next chip or the next seed.
        1970 are nearly all bugs that can be planted in combined-undo-twins (1978): after those, more random tests take the time."""
        name, tree, more, env = f"planted-{seed}", VERIFY, [], {}
        done = lambda: os.path.exists(os.path.join(self.log, name + ".done"))
        if done() and "twins" in CHIPS:     # the proofs are slow there, so they only see what the random tests let pass
            name, tree = "twins-planted-1", os.path.join(versions.ROOT, "undotwins", "verify")
            count, layers, more, env = 1970, "fuzz,first8,proofs,long", ["--until-caught"], {"FUZZ_SCALE": "0.25"}
            if done():
                n = int(os.environ.get("NIGHT_PLANT", "1"))
                more = [threading.Thread(target=self.slot, args=(ROUND[i * len(ROUND) // (n + 1):] + ROUND[:i * len(ROUND) // (n + 1)],)) for i in range(1, n + 1)]
                for t in more:
                    t.start()
                for t in more:
                    t.join()
                return
        while done():
            name, seed = name.rsplit("-", 1)[0] + f"-{seed + 1}", seed + 1
        known = os.path.join(self.log, name + ".control")               # first the unchanged chip, treated just like a broken one
        control = not os.path.exists(known)
        p = subprocess.Popen([sys.executable, "-m", "mutate", "--count", str(count), "--seed", name.rsplit("-", 1)[1], "--layers", layers, "--jobs", os.environ.get("NIGHT_PLANT", "1"),
                              *more, *["--control"] * control, "--out", os.path.join(self.log, name + (".control.json" if control else ".json"))], cwd=tree,
                             env=dict(os.environ, NO_CONTROL="1", **env),
                             stdout=open(os.path.join("/tmp", "night-planted.txt"), "a"), stderr=subprocess.STDOUT, start_new_session=True)
        try:
            if p.wait(max(1, self.end - time.time())) == 0:
                open(known if control else os.path.join(self.log, name + ".done"), "w").close()
            elif control:
                print("FAILED planted bugs: the unchanged chip does not pass, see /tmp/night-planted.txt", flush=True)
        except subprocess.TimeoutExpired:
            stop(p)
            # each check of a broken chip runs in a process group of its own, inside the copy of that chip
            for q in filter(str.isdigit, os.listdir("/proc")):
                try:
                    if os.readlink(f"/proc/{q}/cwd").startswith("/tmp/mutant-"):
                        os.kill(int(q), signal.SIGKILL)
                except OSError:
                    pass
        subprocess.run("rm -rf /tmp/mutant-*", shell=True)

    def run(self, plant):
        jobs = [threading.Thread(target=self.slot, args=(s,)) for s in SLOTS if "gates" not in s or GATES]
        jobs.append(threading.Thread(target=self.planted, args=plant))
        for j in jobs:
            j.start()
        for j in jobs:
            j.join()


def summary(log):
    path, total = os.path.join(log, "batches.jsonl"), {}
    if not os.path.exists(path):
        return print("no batch finished: the shortest takes about 100 seconds")
    rows = [json.loads(x) for x in open(path)]
    for r in rows:
        t = total.setdefault(r["kind"], dict(passed=0, FAILED=0, cut=0, examples=0))
        t[r["result"]] += 1
        t["examples"] += r["examples"] * (r["result"] == "passed")
    for k, t in total.items():
        print(f"{k:28} {t['passed']:4} batches passed ({t['examples']} cases), {t['FAILED']} failed, {t['cut']} cut")
    for group in ("planted-", "twins-planted-"):
        rows = [r for f in sorted(os.listdir(log)) if f.startswith(group) and f.endswith(".json") and "control" not in f for r in json.load(open(os.path.join(log, f)))]
        rows = list({(r["file"], r["start"], r["now"]): r for r in rows}.values())       # samples overlap: the newest counts
        if rows:
            names = sorted({n for r in rows for n in r["layers"]})
            print(f"{group[:-1]:14} {len(rows)} bugs;", ", ".join(
                f"{n}: {sum(r['layers'].get(n, [''])[0] == 'killed' for r in rows)}/{sum(n in r['layers'] for r in rows)}" for n in names))
            slow = sum(r["layers"].get(n, [""])[0] in ("crashed", "undecided", "time limit") for r in rows for n in names)
            print(f"               {slow} checks crashed or did not end in time, which does not count as noticing a bug")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--seconds", type=int, default=570)
    a.add_argument("--log", default="/tmp/night")
    a.add_argument("--plant", default="1316,5,first8,fuzz,proofs", help="count, seed, layers")
    a.add_argument("--again", nargs=3, metavar=("KIND", "SEED", "SCALE"))
    a.add_argument("--summary", action="store_true")
    a = a.parse_args()
    if a.again:
        cmd, env, cwd = command(*a.again)
        sys.exit(subprocess.run(cmd, cwd=cwd, env=env).returncode)
    if not a.summary:
        os.makedirs(a.log, exist_ok=True)
        with open("/tmp/night.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            count, seed, layers = a.plant.split(",", 2)
            Night(a.log, a.seconds).run((int(count), int(seed), layers))
    summary(a.log)
