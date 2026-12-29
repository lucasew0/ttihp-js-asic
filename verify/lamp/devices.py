"""python lamp/devices.py [seed] [count] [name=value ...]     made-up devices: the page shows the lesson once, then the device and the chip talk

What is given by name stays fixed for every try, for example white=30 or pictures=1 (see `Room`), look=6 is the chip's own setting. signed=1: the chip has the
lock of idea 69 and the page the right key, signed=2: a wrong one."""

import collections
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from screen import CHIP_KEY, Held, Room  # noqa: E402  (first: it sets the paths)
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402
from plug import Loaded, visit  # noqa: E402
import random  # noqa: E402


def one(job):
    """(family, the showing at which the lesson was understood or 0, messages right, of how many, ms of one showing, messages right if a host loads the program)"""
    seed, i, known = job
    known = dict(known)
    known_maker = {None: None, 1: CHIP_KEY, 2: [x ^ 1 for x in CHIP_KEY]}[known.pop("signed", None)]
    look = {"look": known.pop("look")} if "look" in known else {}
    p = Protocol(seed, i)
    try:
        words = Lesson(p).words
    except ValueError:
        return p.dir + " " + p.family, None, 0, 0, 0, 0
    room = Room(f"{seed} {i}", **known)
    b = Held(room, maker=known_maker, **look)
    out = visit(b, p, random.Random(f"{seed} {i} talk"))
    host = visit(Loaded(), p, random.Random(f"{seed} {i} talk"))
    return p.dir + " " + p.family, b.shows * (out[0] != "lesson not understood" and not b.foul), sum(x is None for x in out), len(out), len(words) * 16 * room.pictures * 1000 / room.rate, sum(x is None for x in host)


def many(seed, count, known, jobs=4):
    with multiprocessing.Pool(jobs) as pool:
        out = [x for x in pool.imap(one, [(seed, i, known) for i in range(count)]) if x[1] is not None]
    return len(out), [sum(x[1] == n for x in out) for n in (1, 2, 3)], sum(x[2] for x in out), sum(x[3] for x in out), sorted(x[4] for x in out), collections.Counter(x[0] for x in out if x[2] < x[3]), sum(x[5] for x in out)


def main():
    seed, count = (sys.argv[1:] + ["0", "40"][len(sys.argv) - 1:])[:2]
    known = {k: float(v) if "." in v else int(v) for k, v in (a.split("=") for a in sys.argv[3:])}
    n, learned, right, of, ms, bad, host = many(seed, int(count), known)
    print(f"{known}: lessons {sum(learned)} of {n} (at showing 1, 2, 3: {learned}), messages {right} of {of} (loaded by a host {host}), a showing takes {ms[0] / 1000:.1f} to {ms[-1] / 1000:.1f} s", dict(bad))


if __name__ == "__main__":
    main()
