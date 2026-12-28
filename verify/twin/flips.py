"""python twin/flips.py [--count N] [--seed S] [--jobs J] [--work DIR]: turn over one stored bit while the chip works. Who notices?

Each run is a job of duty.py with one stored bit turned over at a random moment, compared with the same run left alone:
wires on every clock, the words the host gets and the checksums. Four cases: engines and their copies, or each engine alone;
the bit in an engine that works (its registers, queues and program), or anywhere else in the chip."""

import argparse
import collections
import multiprocessing as mp
import os
import random
import re
import tempfile

import duty

SRC = os.environ.get("VERIFY_SRC", os.path.join(duty.HERE, "../../src"))
HOLD = 0x33                                                         # both pairs, and let the pins go at the first difference


def place(rng, places, engines):
    """A stored bit, every bit equally likely: (block, register, bit), and its name. engines: "02", "13" or "" for the rest of the chip"""
    def mine(block):
        m = re.match(r"(?:engine|store)(\d)", flip_name(block))
        return m[1] in engines if m and engines else not m and not engines
    block, what, name, bits = rng.choices(*zip(*((p, p[3]) for p in places if mine(p[0]))))[0]
    return (block, what, rng.randrange(bits)), f"{flip_name(block)}.{name}"


def flip_name(block):
    return duty.flipchip.NAMES[block]


def wrong_pins(a, b):
    """The first clock on which the two differ, or 0"""
    for x, y in zip(a, b):
        if x != y:
            return min(x[0], y[0])
    return min(a[len(b):] + b[len(a):])[0] if len(a) != len(b) else 0


def work(job):
    seed, count, folder = job
    rng, out, bench = random.Random(seed), [], duty.Bench(SRC, os.path.join(folder, str(seed)))
    names = list(duty.JOBS)
    for k in range(count):
        name, case = names[k % len(names)], ("twins", "alone", "copy", "rest")[k // len(names) % 4]
        bench.setup(name, 0 if case == "alone" else HOLD)
        words = [rng.getrandbits(duty.JOBS[name]["word"]) for _ in range(8)]
        pins, got, sums = bench.play(words)
        assert got == words and not bench.noticed, (name, case, words, got)
        end = bench.n
        spot, where = place(rng, bench.places, {"twins": "02", "alone": "02", "copy": "13", "rest": ""}[case])
        when = rng.randrange(bench.started + 1, end - 400)
        pins2, got2, sums2 = bench.play(words, (when, *spot))
        first = wrong_pins(pins, pins2)
        out.append(dict(job=name, case=case, where=where, when=when, pins=first, data=got != got2 or sums != sums2, noticed=bench.noticed,
                        off=next((n for n, p in pins2 if n > bench.noticed > 0 and p[0] & 3 == 3), 0)))
    return out


def report(runs):
    for case, title in (("alone", "engine alone"), ("twins", "engine with a copy"), ("copy", "in the copy"), ("rest", "in the rest of the chip")):
        r = [x for x in runs if x["case"] == case]
        wrong = [x for x in r if x["pins"] or x["data"]]
        silent = [x for x in r if (x["pins"] or x["data"]) and not x["noticed"]]
        count = collections.Counter("nothing happened" if not (x["pins"] or x["data"] or x["noticed"]) else "wrong, not noticed" if not x["noticed"]
                                    else "noticed before the wires went wrong, or without" if not x["pins"] or x["noticed"] <= x["pins"]
                                    else "noticed after" for x in r)
        late = [x["noticed"] - x["pins"] for x in r if x["noticed"] and x["pins"] and x["noticed"] > x["pins"]]
        print(f"{title}: {len(r)} flips, {len(wrong)} did harm, {len(silent)} of those not noticed | {dict(count)}"
              + (f" | clocks from wrong wire to notice: {dict(sorted(collections.Counter(late).items()))}" if late else ""))
        if case == "twins" and silent:
            print("   ", *silent[:5], sep="\n    ")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=1600)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as folder, mp.Pool(a.jobs) as pool:
        report(sum(pool.map(work, [(1000 * a.seed + k, a.count // a.jobs, folder) for k in range(a.jobs)]), []))
