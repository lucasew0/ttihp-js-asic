"""Is the chip in index.html the chip, and is the page's JavaScript right? It runs what is inside index.html in Node and the Python originals beside it.

    python demos/6-in-your-browser/run.py         needs Node and Verilator, 1 min"""

import ast
import glob
import importlib.util
import json
import multiprocessing
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "../..")
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(ROOT, "verify/teach"), os.path.join(ROOT, "verify/cable")]
from common import Report  # noqa: E402
from plug import Socket, visit  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402
from build import firmware  # noqa: E402
from link import Link  # noqa: E402
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

SPEC = importlib.util.spec_from_file_location("loft", os.path.join(HERE, "../1-spec-to-wire/run.py"))
loft = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(loft)

GOOD = ([0, 1, 2, 3], [0, 1, 2, 3], [255] * 4, 0)
PLUGS = [GOOD, ([0, 4, 2, 3], [0, 4, 2, 3], [255] * 4, 0), ([0, 4, 2, 3], [0, 4, 2, 3], [255, 255, 9, 255], 1), ([0, 1, 2, 3], [2, 0, 3, 1], [255] * 4, 0)]


def attempt(f):
    try:
        return f()
    except Exception:                                   # a text that is no program
        return None


def texts():
    """Every text in the project's Python files, whether it is a program or not, and the names that the byte-engine's programs use"""
    names = {n: v for n, v in vars(R).items() if type(v) is int}
    found = {open(os.path.join(HERE, "../1-spec-to-wire", f)).read() for f in ("loft.bit", "loft.byte")}
    for f in sum((glob.glob(os.path.join(ROOT, d, "**/*.py"), recursive=True) for d in ("sw", "test", "verify", "demos")), []):
        found |= {n.value for n in ast.walk(ast.parse(open(f, encoding="utf-8").read())) if isinstance(n, ast.Constant) and isinstance(n.value, str) and "\n" in n.value}
    return [[t, {**names, "ADDRESS": 5}] for t in sorted(found)]


def near(a, b):
    """The same, apart from the last digits of a logarithm"""
    if isinstance(a, (list, tuple)):
        return isinstance(b, (list, tuple)) and len(a) == len(b) and all(map(near, a, b))
    return a == b or isinstance(a, float) and isinstance(b, (int, float)) and abs(a - b) <= 1e-9 * max(1, abs(a))


def protocol(job):
    p, r = Protocol(*job), random.Random(f"m{job[1]}")
    bits = p.message(r)
    return [p.pulse, p.period, p.width, p.count, p.idle, p.jitter, p.off, bits, p.wave(bits, r), attempt(lambda: Lesson(p).words)]


def one_visit(job):
    b = Socket()
    bad = visit(b, Protocol(*job), random.Random(f"messages {job[0]}/{job[1]}"))
    return [bad, b.out, b.n]


def talk(job):
    """The page's Link.step, on the native simulation"""
    turns, plugs = job
    link = Link()
    edges, sent, got, count, begin = [[], [], [], []], [[], []], [[], []], [0, 0], link.n
    last = [link.sim.level]

    def tick(n):
        done = 0
        while done < n:
            done += link.sim.quiet(n - done)
            v = link.sim.level
            for w in range(4):
                if (v ^ last[0]) >> w & 1:
                    edges[w].append(link.n + done - 1 - begin)
            last[0] = v
    link.tick = tick

    def step(talking=True):
        for i, end in enumerate((link.a, link.b)):
            if (end.read(R.glob(R.MBOX_STAT)) & 7) <= 2 and talking:
                w, count[i] = [count[i] >> 16 & 0xFFFF, count[i] & 0xFFFF], count[i] + 1
                end.write(R.glob(R.MBOX), w[0])
                end.write(R.glob(R.MBOX), w[1])
                sent[i] += w
            k = 0
            while k < 16 and end.read(R.glob(R.MBOX_STAT)) & 0x80:
                got[1 - i].append(end.read(R.glob(R.MBOX)))
                k += 1
    for net_a, net_b, rate, stuck in plugs:
        link.plug(net_a, net_b)
        link.rates(rate)
        link.sim.stuck = stuck
        for _ in range(turns):
            step()
    link.plug(*GOOD[:2])
    link.rates(GOOD[2])
    link.sim.stuck = 0
    for _ in range(2000):
        if all(len(s) == len(g) for s, g in zip(sent, got)):
            break
        step(False)
    return [[s == g for s, g in zip(sent, got)], got, link.n - begin, edges]


def main():
    r, dice = Report("The page index.html beside its Python originals and the native simulation (all of it simulation)"), random.Random(6)
    programs = texts()
    protocols, visits = [[s, i] for s in ("demo", "check") for i in range(200)], [["check", i] for i in range(32)]
    requests, regs, want = [], [0] * 8, []
    for _ in range(200):
        a, w, n, v = dice.choice((5, 5, 5, dice.randrange(16))), dice.getrandbits(1), dice.randrange(8), dice.randrange(256)
        flips, bits = dice.choice(((0, 23),) * 4 + ((1 << dice.randrange(23), 23), (0, dice.randrange(1, 23))))
        requests.append([a << 12 | w << 11 | n << 8 | v, flips, bits])
        fine = a == 5 and not flips and bits == 23
        if fine and w:
            regs[n] = ((regs[n] >> 8) + 1 & 255) << 8 | v
        want.append([regs[n], []] if fine else None)
    same = [c for c in loft.MISTAKES.values() if set(c) <= {"bits", "code"}]
    planted = [[c.get("bits", loft.BITS), c.get("code", loft.BYTES)] for c in same]
    cables = [[60, PLUGS]]
    jobs = dict(texts=programs, protocols=protocols, visits=visits, loft=[[[loft.BITS, loft.BYTES], requests], *[[p, requests[:60]] for p in planted]], cable=cables)
    Socket()                                            # compile once
    Link.make(None)
    node = lambda: subprocess.run(["node", os.path.join(HERE, "check.js")], input=json.dumps(jobs), capture_output=True, text=True)  # noqa: E731
    with multiprocessing.Pool() as pool:
        ours = pool.map_async(protocol, protocols, chunksize=8), pool.map_async(one_visit, visits, chunksize=1), pool.map_async(talk, cables)
        page = node()
        ours = [json.loads(json.dumps(x.get())) for x in ours]
    if page.returncode or not page.stdout:
        sys.exit(page.stderr[-2000:])
    page = json.loads(page.stdout)
    r.line(int(page["firmware"] == json.loads(json.dumps(firmware()))), 1, "the programs in the page are those of the other demos")
    bit = [attempt(lambda: (lambda p: [p.words, p.wrap_target, p.wrap])(assemble(t))) for t, _ in programs]
    byte = [attempt(lambda: basm(t, consts=n)[0]) for t, n in programs]
    for name, a, b in ("bit", bit, page["bit"]), ("byte", byte, page["byte"]):
        real = [(x, y) for x, y in zip(a, b) if x is not None]
        r.line(sum(x == y for x, y in real), len(real), f"programs in the project's files give the same words in the page's {name}-engine assembler")
    r.line(sum(map(near, ours[0], page["protocols"])), len(protocols), "made-up protocols: the same timing, wave and program as in Python")
    r.line(sum(map(near, ours[1], page["visits"])), len(visits), "devices plugged in: every edge of the chip in the same half clock as in the native simulation")
    r.line(sum(a == b for a, b in zip(page["loft"][0], want)), len(want), "requests on the Loft bus: the answer, or the silence, that SPEC.md wants")
    r.line(sum(a != want[:60] for a in page["loft"][1:]), len(planted), "planted mistakes in the Loft programs are noticed by the page's judge")
    a, b = ours[2][0], page["cable"][0]
    r.line(int(a == b), 1, f"cable cut, grounded, slow and swapped: {sum(map(len, a[3])):,} edges of the wires and {sum(map(len, a[1])):,} words as in the native simulation")
    r.line(sum(b[0]), 2, "directions in which every word arrived once and in order")
    r.end()


if __name__ == "__main__":
    main()
