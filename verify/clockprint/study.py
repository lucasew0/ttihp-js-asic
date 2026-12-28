"""python clockprint/study.py FIRST COUNT [--same | --cars] [--chip] [--out FILE]

One made-up bus for each seed: six nodes with crystals of their own (20 millionths standard deviation, 60 at most), one kind
of frame each, 100 frames a second of every kind, one frame in five starts together with another node's, edges shake by 5 ns,
all clocks wander with the temperature. The chip learns, listens to an honest bus, and then one node falls silent and
another one sends its frames, with right contents and checksums.

--same: the other one has the very same clock. A control, because then nothing can be heard.
--cars: the nodes have the clocks that Cho and Shin measured in three cars (USENIX Security 2016), and every one of them
takes over from every other; FIRST and COUNT pick from the 66 cases.
Without --chip the firmware runs on paper (paper.py), some 100 times faster."""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import canbus as B  # noqa: E402
import paper as P  # noqa: E402
import voices as V  # noqa: E402

NODES, WANDER = 6, 0.3                      # millionths in a second, one standard deviation
IDS = (0x0C4, 0x1A6, 0x25D, 0x3B1, 0x4F2, 0x5E8, 0x6A3)
CARS = {"Honda Accord 2013": (78.4, 199.8, 265.7, 95.78), "Toyota Camry 2010": (345.3, 276.5, 334.1, 460.1, 142.5, 26.1, 58.7),
        "Dodge Ram Pickup 2010": (351.7, 295.3, 24.5, 110.3)}
CASES = [(car, a, b) for car, c in CARS.items() for a in range(len(c)) for b in range(len(c)) if a != b]


def play(seed, honest=3000, false=3500, same=False, chip=False, case=None):
    """Rounds of one frame from each node. Returns a dict."""
    rng = B.seeded(seed)
    own = B.crystal(rng)
    bus = (B.Bus if chip else P.PaperBus)(rng, chip_ppm=own, chip_wander=WANDER)
    if chip:
        V.setup(bus.board)
    clocks = CARS[case[0]] if case else [B.crystal(rng) for _ in range(NODES)]
    nodes = [B.Node(p, WANDER) for p in clocks]
    n = len(nodes)
    kinds = [B.message(rng, i) for i in IDS[:n]]
    a, b = case[1:] if case else rng.sample(range(n), 2)
    name, alarms = {}, []

    def rounds(count, speakers, start):
        for k in range(start, start + count):
            for j in rng.sample(range(n), n):
                f = kinds[j]()
                bits = f.wire()[:16]
                name[int("".join(map(str, bits)), 2)] = j
                bus.send(f, speakers[j], seconds=0.01 / n, rival=1 if rng.random() < 0.2 else None)
            if not chip or k % 8 == 7:
                new = V.alarms(bus.board) if chip else bus.alarms
                alarms.extend((k, name[x[0]], x[1], name.get(x[2]), x[3]) for x in new)
                if not chip:
                    bus.alarms.clear()
    rounds(honest, nodes, 0)
    before = list(alarms)
    alarms.clear()
    speakers = list(nodes)
    speakers[a] = B.Node(nodes[a].ppm, WANDER) if same else nodes[b]
    gap = speakers[a].ppm - nodes[a].ppm
    others = [abs(nodes[b].ppm - x.ppm) for j, x in enumerate(nodes) if j not in (a, b)]
    rounds(false, speakers, honest)
    hit = [x for x in alarms if x[1] == a]
    return dict(seed=seed, gap=round(gap, 1), false_before=len(before), others=len(alarms) - len(hit), found=bool(hit),
                after=hit[0][0] - honest + 1 if hit else None, named=[x[3] == b for x in hit[:3]],
                nearest_other=round(min(others), 1))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("first", type=int)
    p.add_argument("count", type=int)
    p.add_argument("--same", action="store_true")
    p.add_argument("--cars", action="store_true")
    p.add_argument("--chip", action="store_true")
    p.add_argument("--out")
    a = p.parse_args()
    for seed in range(a.first, a.first + a.count):
        r = play(seed, same=a.same, chip=a.chip, case=CASES[seed] if a.cars else None)
        print(r, flush=True)
        if a.out:
            with open(a.out, "a") as f:
                f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
