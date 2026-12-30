"""Made-up devices with made-up wiring, good and bad. Can the chip say what is wrong?

  python scope/patient.py SEED 0 20 [trust | hasty]      controls: the pins' levels are not measured, or the slow voltage gets no time
  python scope/patient.py SEED 0 20 near                 only pull-ups between good and too weak"""

import math
import os
import random
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

from scope import Scope  # noqa: E402  (first: it sets the paths)
from copper import Wire  # noqa: E402
from doctor import Doctor  # noqa: E402
from made_up import Protocol  # noqa: E402

KINDS = ("fine, open", "fine, driven", "pull-up too weak", "nobody there", "device of a lower voltage", "somebody holds it down", "somebody holds it up")


def patient(seed, i, board, share=None):
    """`share`: a pull-up with which the wire takes this part of the shortest pulse to rise (to 90 %)
    -> (kind, the right words, Wire, shortest pulse in ns, what a perfect instrument would measure)"""
    r = random.Random(f"patient/{seed}/{i}")
    kind = "pull-up too weak" if share else KINDS[i % len(KINDS)]
    open_ = kind in ("fine, open", "pull-up too weak") or kind == "somebody holds it up" and r.random() < 0.5
    pulse = math.exp(r.uniform(math.log(1500), math.log(12000)))
    k = r.randrange(1000)
    while True:
        p = Protocol(f"scope/{seed}", k, (pulse, pulse))
        if p.lanes == 1 and p.family != "reply" and (p.idle or not open_):
            break
        k += 1
    events, t = [], 0.0
    for _ in range(12):
        w = p.wave(p.message(r), r)
        events += [(t + max(0, x), v[0]) for x, v in w]
        t = events[-1][0] + (p.width + 2) * p.period
    load = r.uniform(30e-12, 250e-12)
    a = dict(on=r.uniform(20, 90), load=load)
    if open_:
        weak = kind == "pull-up too weak"
        a["up"] = pulse * 1e-9 * (share or (r.uniform(0.9, 2.5) if weak else r.uniform(0.05, 0.4))) / 2.3 / load
        a["up"] = max(a["up"], 1000.0) if not weak else a["up"]
    if kind == "device of a lower voltage":
        a["high"] = r.choice((1.8, 2.5, 2.2)) / 3.3
    if kind == "somebody holds it down":
        a["held"] = (a["on"] * r.uniform(0.6, 2), 0.0)
    if kind == "somebody holds it up":
        a["held"] = (a["on"] * r.uniform(0.6, 2), 1.0)
    if kind == "nobody there":
        events, a = None, dict(load=load, up=r.choice((None, 4700.0)), held=r.choice((None, (50.0, 0.0))))
    w = Wire(events, board, period=t, **a)
    ideal = w.ideal if events else {}
    word = {"fine, open": "fine", "fine, driven": "fine", "pull-up too weak": "rises too slowly", "nobody there": "flat", "somebody holds it up": "low too high"}.get(kind, "high too low")
    return kind, word, w, pulse, ideal


def visit(seed, i, trust=False, share=None, **k):
    """A new board for every seven patients"""
    board = f"{seed}/{i // 7}"
    kind, word, wire, pulse, ideal = patient(seed, i, board, share)
    d = Doctor(Scope(wire, **k), trust)
    return kind, word, d.look(pulse), pulse, ideal


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    good = Counter()
    for i in range(a, b):
        if "near" in sys.argv:
            share = random.Random(f"near/{seed}/{i}").uniform(0.3, 1.0)
            _, _, x, pulse, ideal = visit(seed, i, share=share)
            print(f"{share:.2f} true {2.3 * ideal['tau'] / pulse:.2f} measured {2.3 * (x['tau'] or 0) / pulse:.2f} high {x['high']:.2f} ({ideal['high']:.2f}) {x['word']}", flush=True)
            continue
        kind, word, x, pulse, ideal = visit(seed, i, "trust" in sys.argv, **(dict(settle=20) if "hasty" in sys.argv else {}))
        right = x["word"] == word or word == "rises too slowly" and x["word"] == "rises slowly"
        good[right] += 1
        num = lambda v, f="{:.2f}": "-" if v is None else f.format(v)
        print("ok " if right else "NO ", i, kind, "->", x["word"], f"| pulse {pulse:.0f} ns, high {num(x['high'])} ({num(ideal.get('high'))}), low {num(x['low'])} ({num(ideal.get('low'))}),",
              f"tau {num(x['tau'], '{:.0f}')} ({num(ideal.get('tau'), '{:.0f}')})", flush=True)
    print(f"{good[True]} of {b - a} right")
