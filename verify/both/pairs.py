"""Two made-up protocols at the same time on one wire, one each way.

  python3 pairs.py SEED 0 40 [train|plain|alone|two]     plain: without the third resistor; alone: only one end talks; two: a wire each way;
                                                 train: first both ends look for the middle of their inputs"""

import copy
import random
import sys
from collections import Counter

import both as B  # isort: skip  (first: it sets the paths)
import train as T
from made_up import Protocol


def one_wire(seed, i, shortest=(40, 4000)):
    """A made-up protocol with a single wire whose messages fit into the queue"""
    r = random.Random(f"{seed}/{i}/pick")
    while True:
        p = Protocol(f"{seed}/{i}", r.randrange(10 ** 6) * 8 + r.randrange(5), shortest)
        try:
            s, h = B.sender(copy.copy(p)), B.listener(copy.copy(p))
        except ValueError:
            continue
        if all(len(s[0].send(p.message(random.Random(k)))) <= 4 for k in range(3)) and len(s[1]) <= 32:
            return p, s, h


def length(p, bits):
    q = copy.copy(p)
    q.jitter = q.off = 0
    return q.wave(bits, random.Random(0))[-1][0] + 2 * p.period


def wires(r):
    """Resistors 1 % off, pins of 20 to 60 ohm before the 56 ohm resistor, cable of 90 to 110 ohm, middle of the input anywhere in 0.45 to 0.55"""
    return dict(metres=r.choice([0.2, r.uniform(0.2, 5), r.uniform(5, 100)]), z=r.uniform(90, 110), rs=[56 * r.uniform(0.99, 1.01) + r.uniform(20, 60) for _ in "ab"],
                ra=[1e3 * r.uniform(0.99, 1.01) for _ in "ab"], rb=[2.2e3 * r.uniform(0.99, 1.01) for _ in "ab"], loss=r.uniform(0.95, 1), pf=r.uniform(4, 10),
                limits=[r.uniform(0.45, 0.55) for _ in "ab"], noise=0.01, late=r.choice([-1, 0, 1]))


def pair(seed, i, how="", messages=3, shortest=(40, 4000), late=20000, **k):
    """{what: how often}: messages that arrived, of both directions, and how long both were talking at once.
    `late`: the second chip is switched on up to so many clocks after the first one"""
    r = random.Random(f"{seed}/{i}/both")
    p, ps, ph = one_wire(seed, 2 * i, shortest)
    q, qs, qh = one_wire(seed, 2 * i + 1, (max(shortest[0], p.pulse / 3), min(shortest[1], p.pulse * 3)))         # about as fast, so that both talk at once
    a, b = B.connect(B.End(ps, qh, r.uniform(0, 1e-4)), B.End(qs, ph), (B.Two if how == "two" else B.Wire)(**(wires(r) | k), seed=i, plain=how == "plain"))
    out, bad = Counter(), Counter()
    if how == "train":
        T.begin(a)
        a.clock(r.randrange(late))
        T.begin(b)
        steps = T.finish(a), T.finish(b)
        assert None not in steps, "no end of the training"
        out["steps from the middle one"] += sum(abs(x - 4) for x in steps)
    for m in range(messages):
        a.fresh(), b.fresh()
        x, y = p.message(r), q.message(r)
        lx, ly = length(p, x), length(q, y)
        ready = a.load(x), b.load(y) if how != "alone" else 0
        far = 5 * k.get("metres", 100)
        t = max(*ready, a.t, b.t)
        a.fire, b.fire = t + r.uniform(0, ly * 0.7), t + r.uniform(0, lx * 0.7)
        end = max(a.fire + lx, b.fire + ly) + far + 1000 + 3 * max(p.period, q.period)
        a.clock(int((end - a.t) / B.CLOCK_NS))
        out["messages"] += 1 + (how != "alone")
        for way, right in ((p, b.got() == x), (q, how == "alone" or a.got() == y)):
            out["right"] += right and (way is p or how != "alone")
            bad[f"wrong: {way.family} {way.pulse:.0f} ns"] += not right
        out["ns together"] += int(max(0, min(a.fire + lx, b.fire + ly) - max(a.fire, b.fire)))
        out["ns of the longer"] += int(max(lx, ly))
    return out + bad


if __name__ == "__main__":
    seed, a, z = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    how, k = "", {}                     # also: z=75 limits=0.4,0.6 rb=2400,2000 noise=0.04 loss=0.8 shortest=40,120, see Wire
    for x in sys.argv[4:]:
        if "=" in x:
            v = [float(y) for y in x.split("=")[1].split(",")]
            k[x.split("=")[0]] = v if len(v) > 1 else v[0]
        else:
            how = x
    total = Counter()
    for i in range(a, z):
        c = pair(seed, i, how, **k)
        total += c + Counter({"pairs": 1, "pairs all right": c["right"] == c["messages"]})
        if c["right"] != c["messages"]:
            print(i, dict(c), flush=True)
    print(dict(total))
