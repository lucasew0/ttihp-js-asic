"""Made-up devices with good and bad wiring, a chip, a monitor and somebody who looks at it.

  python beam/show.py SEED 0 7 [hasty | unmarked]      controls: the slow voltage gets no time, or the probe was at the device when the button was pressed
  python beam/show.py photo SEED 0 FILE.png"""

import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

from beam import BASE, MARK, Beam  # noqa: E402  (first: it sets the paths)
import monitor  # noqa: E402
from eye import LOOK_NS, Seen, verdict  # noqa: E402
from monitor import Complaint  # noqa: E402
from patient import patient  # noqa: E402

LONG = 34                               # ms: two pictures of the monitor


def press(b, pin, ms=60):
    b.ui |= 1 << pin
    b.run(ms)
    b.ui &= ~(1 << pin)


def visit(seed, i, probe=1, limit=None, **k):
    """-> (kind, right words, pulse, ideal, Beam) with the probe back at the device. A new board for every seven patients"""
    kind, word, wire, pulse, ideal = patient(seed, i, f"{seed}/{i // 7}")
    if limit:                                                   # where the pin SENSE changes, and by how much more on the way up than down
        wire.s.limit[1], wire.s.hyst = limit
    b = Beam(wire, **k)
    b.probe = probe
    press(b, MARK, 120)
    b.probe = 0
    return kind, word, pulse, ideal, b


def turn(b, long):
    """Press BASE until the picture is at least `long` ns, if it can be"""
    want = next((n for n in range(4) if 64 * LOOK_NS[n] > long), 3)
    while b.read(b.names["WHICH"]) != want:                     # a press must last until the next sweep begins, 0.05 s
        for level in (1, 0):
            b.ui = level << BASE
            while bool(b.read(b.names["WAS"])) != bool(level):
                b.run(1)


def sweep(b):
    """Wait until all of the picture is newer than now -> how long one took, ms"""
    n, last, t = 0, b.read(b.names["PLACE"]), 0
    while n < 2:
        b.run(1)
        t += n
        now = b.read(b.names["PLACE"])
        n += now < last
        last = now
        assert t < 2000
    return t


def trial(seed, i, **k):
    kind, word, pulse, ideal, b = visit(seed, i, **k)
    try:
        seen, took = [], []
        for long in (1.1 * pulse, 4 * pulse):
            turn(b, long)
            took.append(sweep(b))
            seen.append([Seen(p) for p in monitor.pictures(b.film(3.2 * 17))])
        near, wide = (s[-1] for s in seen)
        return kind, word, pulse, ideal, verdict(wide, near, pulse) | dict(took=took, torn=sum(x.torn for s in seen for x in s), base=(near.base, wide.base), lines=wide.lines), None
    except Complaint as e:
        return kind, word, pulse, ideal, None, str(e)


if __name__ == "__main__":
    if sys.argv[1] == "photo":
        kind, _, pulse, _, b = visit(sys.argv[2], int(sys.argv[3]))
        turn(b, 2 * pulse)
        sweep(b)
        monitor.png(monitor.pictures(b.film(3.2 * 17))[-1], sys.argv[4], (90, 255, 140))
        raise SystemExit(print(kind))
    seed, a, z = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    how = dict(settle=60) if "hasty" in sys.argv else {}
    good = Counter()
    for i in range(a, z):
        kind, word, pulse, ideal, x, wrong = trial(seed, i, **how)
        good[bool(x) and x["word"] == word] += 1
        if wrong:
            print("NO ", i, kind, "->", wrong, flush=True)
            continue
        num = lambda v, f="{:.2f}": "-" if v is None else f.format(v)
        print("ok " if x["word"] == word else "NO ", i, kind, "->", x["word"], f"| pulse {pulse:.0f} ns, high {num(x['high'])} ({num(ideal.get('high'))}), low {num(x['low'])}",
              f"({num(ideal.get('low'))}), tau {num(x['tau'], '{:.0f}')} ({num(ideal.get('tau'), '{:.0f}')}), new every {x['took']} ms, base {x['base']}, lines {x['lines']}, torn {x['torn']}", flush=True)
    print(f"{good[True]} of {z - a} right")
