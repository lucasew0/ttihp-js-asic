"""Two chips on four wires that may be swapped, cut, shorted or pulled while they talk, or lose their power.

    python demos/4-any-cable/run.py              40 cables that chance made up, and 9 with a chip that lacks one idea
    python demos/4-any-cable/run.py --seed 99    40 others: any number gives new ones
    python demos/4-any-cable/run.py --picture    draw wave.svg again

The program is verify/cable/cable.py, the wires are verify/cable/cable.v, and study.py there draws the cables."""

import argparse
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../verify/cable")]
from common import CHIP_COLOR, SOFT, Picture, Report, at  # noqa: E402
from link import OPEN, Link, Talk  # noqa: E402
from study import one  # noqa: E402

WHAT = dict(plug="cables plugged in any order, some wires open, shorted, touching or slow",
            pull="cables pulled out and changed five or more times during the talk", cut="good cables of which one to three wires are cut for good")
POWER = "cables on which a chip loses its power one to three times and comes back"


def picture(path):
    link = Link(rate=(255, 180, 255, 120))
    waves, sim, us = [[] for _ in range(4)], link.sim, lambda: link.n / 60

    def tick(n):                                        # as Link.tick, with a record of every edge
        done = 0
        while done < n:
            done += sim.quiet(n - done)
            for i, w in enumerate(waves):
                v = sim.level >> i & 1
                if not w or w[-1][1] != v:
                    w.append(((link.n + done) / 60, v))
    talk = Talk(link, 5)
    talk.go(400_000)
    link.tick = tick
    start, cuts, left = us(), {}, [0, 1, 2, 3]
    for n in (2, 0, 3):
        talk.go(6_000)
        left[n], cuts[n] = OPEN, us()
        link.plug(left, (0, 1, 2, 3))
    talk.go(9_000)
    end = us()
    del link.tick
    assert talk.finish()
    p = Picture(800, 300, "Three of four wires between two chips are cut, one after the other")
    p.text(20, 26, "Two chips talk over four wires. Three of them are cut, one after the other", 14, weight=600)
    x = lambda t: 90 + (t - start) * 690 / (end - start)  # noqa: E731
    for i, w in enumerate(waves):
        y = 76 + 50 * i
        p.text(20, y - 7, f"wire {i + 1}", 12)
        stop = cuts.get(i, end)
        p.wave(w, start, stop, 90, x(stop), y, 24, CHIP_COLOR, 0.8)
        if i in cuts:
            p.path([(x(stop), y - 32), (x(stop), y + 8)], "#c0182b", 2)
            p.text(x(stop) + 6, y - 8, "cut", 12, "#c0182b", weight=600)
    said = sum(len(v) for v in talk.sent.values())
    p.text(20, 264, f"{end - start:.0f} us. {said:,} words went both ways in this run; every one arrived once and in order.", 12, SOFT)
    p.text(20, 282, "Simulated from the Verilog of two chips.", 11, SOFT)
    p.save(path)
    assert all(at(w, start) in (0, 1) for w in waves)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--seed", type=int, default=9000)
    a.add_argument("--count", type=int, default=10)
    a.add_argument("--picture", action="store_true")
    a = a.parse_args()
    if a.picture:
        return picture(os.path.join(HERE, "wave.svg"))
    Link.make(None)                                     # compiles once, before several processes want it
    r = Report(f"Any cable will do, seed {a.seed}, in simulation of the Verilog of two chips")
    jobs = [(w, a.seed + i, None) for w in WHAT for i in range(a.count)] + [("back", a.seed + i, None) for i in range(a.count)]
    jobs += [("cut", a.seed + i, "return") for i in range(6)] + [("back", a.seed + i, "bell") for i in range(3)]
    with multiprocessing.Pool() as pool:
        rows = pool.map(one, jobs, chunksize=1)
    back, control, deaf = rows[3 * a.count:4 * a.count], rows[4 * a.count:][:6], rows[4 * a.count + 6:]
    for w, text in WHAT.items():
        part = [x for x in rows[:3 * a.count] if x[0] == w]
        r.line(sum(x[2] for x in part), len(part), f"{text}: {sum(sum(x[3]['words']) for x in part):,} words, each once and in order")
    falls = [x for row in back for x in row[3]["log"]]
    r.line(sum(x[2] for x in back), len(back), f"{POWER} ({len(falls)} times in all): the other host is told, and all that is said after that arrives. "
           f"At most {max(x['lost'] for x in falls)} words that were under way are gone")
    print(f"  control: a program that does not send a lost message again gets {sum(x[2] for x in control)} of {len(control)} cut cables right")
    print(f"  control: a program that does not listen for a chip that has begun anew gets {sum(x[2] for x in deaf)} of {len(deaf)} right after a loss of power")
    r.end()


if __name__ == "__main__":
    main()
