"""Break the device at any moment, in every way, and compare what the computer saw with a device that never fails.

    python3 campaign.py sweep  [first last]     one fixed job, broken at evenly spread moments, seven ways
    python3 campaign.py random [first last]     random jobs, devices, bus speeds; one to three failures each
    python3 campaign.py again  [first last]     a second failure at every moment of the rescue from the first
    python3 campaign.py rewrite [first last]    random, but the job writes the same few registers again and again
    python3 campaign.py giveup [first last]     the device is away for longer than the chip is willing to wait
    python3 campaign.py healthy [first last]    random jobs without a failure: nothing may be restarted
Each seed is one job. --core FILE tests another core.asm, --src DIR another chip."""
import argparse
import collections
import concurrent.futures
import random
import re
import time

import golden
import lib

KINDS = {1: "no power", 2: "forgets all", 3: "SDA stuck", 4: "SCL stuck", 5: "needs three restarts", 6: "hangs", 7: "SDA stuck twice"}
CANARY = {"regs": (0x3F, 0xA5), "banks": (0x77, 0xA5)}


def job(rng, kind, size, few=False):
    """a script the way drivers write them: settings, polls, bursts, other addresses, pauses"""
    s = []
    for _ in range(size):
        x = rng.random()
        if x < .06:
            s.append(("w" if rng.random() < .5 else "r", *rng.choice([(0x50, [1, 2]), (0x67, [0]), (0x69, [3, 4, 5])])))
            if s[-1][0] == "r":
                s[-1] = ("r", s[-1][1], 2)
        elif x < .14:
            s.append(("p", rng.randrange(500, 60000)))
            continue
        elif kind == "regs":
            n = rng.choice([1, 1, 2, 3, 6])
            a = rng.randrange(0, 0x3F - n) if not few else rng.randrange(4)
            if x < .5:
                s.append(("w", 0x68, [a] + [rng.randrange(256) for _ in range(n)]))
                if rng.random() < .15:
                    s.append(("r", 0x68, rng.randrange(1, 5)))
            elif x < .9:
                s.append(("w", 0x68, [rng.choice([a, 0x40 + a])]))
                if rng.random() < .4:
                    s.append((".",))
                s.append(("r", 0x68, rng.choice([1, 2, 6, 14, 20])))
            else:
                s.append(("r", 0x68, rng.randrange(1, 9)))
        else:
            if x < .3:
                s.append(("w", 0x68, [0, rng.randrange(8), rng.choice([0x5A, 0x5A, 0])]))
            elif x < .4:
                s.append(("w", 0x68, [1, rng.choice([0x5A, 0])]))
            elif x < .7:
                s.append(("w", 0x68, [rng.randrange(2, 14), rng.randrange(256), rng.randrange(256)]))
            else:
                s.append(("w", 0x68, [rng.randrange(0, 0x20)]))
                s.append(("r", 0x68, rng.choice([1, 2, 5, 14])))
        s.append((".",))
    return s


def world(seed, kind):
    rng = random.Random(seed)
    o = dict(type=("regs", "banks").index(kind), seed=rng.randrange(1 << 30), half=rng.choice([75, 75, 120, 300]), rise=rng.choice([4, 10, 18]),
             stretch=rng.choice([0, 0, 40, 700]), dip=rng.choice([0, 0, 300, 5000]), boot=rng.choice([100, 20000, 60000]))
    if kind == "regs" and rng.random() < .25:
        o["nack"] = rng.randrange(3, 6)          # takes only so many bytes at once
    return rng, o


def canary(kind, o):
    """has to differ from what the register holds after power-up"""
    g = (golden.Registers if kind == "regs" else golden.Banks)(o["seed"])
    reg, val = CANARY[kind]
    g.ptr = reg
    return reg, val ^ 0xFF if g.read(1) == [val] else val


def expect(kind, o, script):
    g = (golden.Registers if kind == "regs" else golden.Banks)(o["seed"])
    g.write(list(canary(kind, o)))
    g.ptr = 0
    return golden.transcript(g, script, o["nack"] - 1 if "nack" in o else None)


def giveup(a):
    """The computer has to get an error, not a hang, and whatever was acknowledged has to be there in the end."""
    _, seed, core, src, chip, _, rude = a
    exe, rng = lib.build(src), random.Random(seed)
    script = [t for t in job(rng, "regs", 6) if t[0] != "p"] + [("p", 3000000), ("w", 0x68, [0x00]), ("r", 0x68, 20), (".",)]
    im = lib.chips.image(chip, canary=CANARY["regs"], beat=4, tries=2, core=core)
    o = dict(seed=seed, limit=100000000, rude=rude * (seed + 1))
    base = lib.run(exe, im, script, **o)[0]
    rs = [r for r in lib.run(exe, im, script, sorted((rng.randrange(base["end"] - 3100000), 5) for _ in range(8)), endpause=2000000, **o) if r["kill"] >= 0]
    bad, n = [], collections.Counter()
    for r in rs:
        g, i = golden.Registers(seed), 0
        g.write(list(CANARY["regs"]))
        for part in r["log"].split(".")[:-1]:
            for word in re.findall(r"([wr])([^wr]*)", part):           # what the computer believes to have written
                t = script[i]
                while t[0] not in "wr":
                    i += 1
                    t = script[i]
                if word[0] == "w" and t[1] == 0x68:
                    g.write(t[2][:max(0, word[1].count("+") - 1)])
                i += 1
            while i < len(script) and script[i][0] != ".":
                i += 1
            i += 1
        last = "".join("%02x" % v for v in g.reg[:20])
        n["errors seen by the computer"] += "!" in r["log"] or "ffff" in r["log"]
        n["longest"] = max(n["longest"], r["stretch"])
        if "HANGS" in r["log"] or not r["log"].endswith("w++r+" + last + ".") or r["regs"] != g.state():
            bad.append((seed, "away", r, (last, g.state())))
    return seed, len(rs), n, bad


def one(a):
    if a[0] == "giveup":
        return giveup(a)
    what, seed, core, src, chip, limit, rude = a
    kind = "regs" if seed % 4 else "banks"
    exe = lib.build(src)
    rng, o = world(seed, kind)
    if what == "sweep":
        kind, rng = "regs", random.Random(1)
        o = dict(type=0, seed=7, half=75, rise=18, stretch=0, dip=0, boot=20000)
    script = job(rng, kind, 14 if what in ("sweep", "rewrite") else rng.randrange(4, 14), what == "rewrite")
    im = lib.chips.image(chip, canary=canary(kind, o), mode=int(kind == "regs"), beat=4, tries=12, core=core)
    want = expect(kind, o, script)
    o.update(endpause=2000000, limit=limit, rude=rude * (seed + 1))
    base = lib.run(exe, im, script, **o)[0]
    kills, rng = [], random.Random(seed + 10 ** 6)
    if what == "sweep":
        kills = [(rng.randrange(base["end"] + 3000), k) for k in KINDS for _ in range(6)]
    elif what in ("random", "rewrite"):
        for _ in range(16):
            k = [rng.randrange(base["end"] + 3000), rng.choice([1, 2, 2, 2, 3, 4, 5, 6, 7])]
            for _ in range(rng.choice([0, 0, 1, 2])):
                k += [int(10 ** rng.uniform(1, 6.3)), rng.choice([1, 2, 2, 3, 4, 6])]
            kills.append(tuple(k))
    elif what == "again":
        once = [(rng.randrange(base["end"] + 3000), rng.choice([1, 2, 6])) for _ in range(16)]
        for r in lib.run(exe, im, script, sorted(once), **o):       # how long did the rescue hold the computer?
            if r["kill"] >= 0:                                        # mostly hit its end, where the settings are repeated
                end = max(r["stretch"], 60000)
                kills.append((r["kill"], r["kind"], end - rng.randrange(rng.choice([6000, 6000, 60000, end])), 2))
    kills.sort()
    bad, n = [], collections.Counter()
    if (base["log"], base["regs"]) != want or base["saves"] or base["cycles"]:
        bad.append((seed, "healthy", base, want))
    rs = lib.run(exe, im, script, kills, **o) if kills else []
    if len(rs) != len(kills) + 1 and kills:
        bad.append((seed, "runs missing", len(rs), len(kills)))
    for r in rs:
        if r["kill"] < 0:
            continue
        n[KINDS[r["kind"]]] += 1
        n["saves"] += r["saves"]
        n["longest"] = max(n["longest"], r["stretch"])
        if (r["log"], r["regs"]) != want:
            bad.append((seed, KINDS[r["kind"]], r, want))
    return seed, len(rs) or 1, n, bad


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["sweep", "random", "healthy", "again", "rewrite", "giveup"])
    p.add_argument("first", type=int, nargs="?", default=0)
    p.add_argument("last", type=int, nargs="?", default=40)
    p.add_argument("--core")
    p.add_argument("--src")
    p.add_argument("--chip", default="combined")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--limit", type=int, default=400000000, help="clocks before a run counts as hanging")
    p.add_argument("--rude", action="store_true", help="every computer, not only that of the odd seeds, ends some readings or begins anew inside the last clock")
    p.add_argument("--stop", action="store_true", help="stop at the first difference")
    a = p.parse_args(argv)
    lib.build(a.src)
    core = open(a.core or lib.CORE).read()       # read once: a long run is not disturbed by an editor
    t, runs, total, bad = time.time(), 0, collections.Counter(), []
    with concurrent.futures.ProcessPoolExecutor(a.jobs) as ex:
        for seed, k, n, b in ex.map(one, [(a.what, s, core, a.src, a.chip, a.limit, a.rude or s % 2) for s in range(a.first, a.last)]):
            runs += k
            m = max(total["longest"], n["longest"])
            total += n
            total["longest"] = m
            bad += b
            if bad and a.stop:
                ex.shutdown(cancel_futures=True)
                break
    print(f"{a.what} {a.first}-{a.last - 1}: {runs} runs, {len(bad)} differ, {time.time() - t:.0f} s;",
          ", ".join(f"{k} {v}" for k, v in total.items() if k not in ("longest",)), f"; longest hold {total['longest'] / 6e4:.1f} ms")
    for b in bad[:6]:
        print("  seed", b[0], b[1])
        if isinstance(b[2], dict):
            print("   ", {k: v for k, v in b[2].items() if k not in ("log", "regs")})
            print("    saw ", b[2]["log"], "\n    want", b[3][0], "\n    registers", "same" if b[2]["regs"] == b[3][1] else "differ")
    return bad


if __name__ == "__main__":
    raise SystemExit(bool(main()))
