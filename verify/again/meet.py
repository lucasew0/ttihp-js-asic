"""python again/meet.py [--frames N] [--without IDEA]          how two chips of ANY CABLE (verify/cable) find out that one of them is new, and every path

Either chip may lose its power at any moment and as often as it likes. A chip that begins knows nothing, the other one still has its old count.
Both may only go on when both have begun anew, and nothing that was said before may be taken for something said after.

  off    no power, or it is being loaded                     longer than any frame lives (3 ticks): new
  new    just begun, says 1                                  hears 1: heard   hears 2: waits
  heard  says 2, "I have heard you", takes no message        hears anything else than 1 (now the other one has heard it): waits
  waits  the same, but listens to nothing                    after 5 ticks: talks
  talks  says messages                                       hears 1: begins anew itself, new

A frame may get lost, and those of different wires may overtake each other, but one that has not been heard after a certain time (the longest frame
and the longest time until the program looks) is gone. A clock on the wall ticks twice in that time, so a frame lives through two ticks
at most. A tick is 12,900 clocks: the longest time from the moment in which a
frame is made until the other chip has looked at it was 21,310 clocks in the chips (two ticks), the program waits at least 64,512 (five), and loading
it takes a host more than 65,000 (three are needed). Anything may happen between two ticks. What was on the way to a chip while it had
no power does not arrive: nobody was there when it began, and the rest of it has no right check. Each start of a chip has a name of its own here, which the chips do not know. A chip that takes
a message remembers whose it was. Wrong is: messages from two different starts of the other end, or from one that itself listens to another start of
this one. Wrong is also to begin anew because of a chip that did not (its host would lose words for nothing). Only equal or not equal matters for the names, so a finite number of states covers any number of starts."""

import argparse
import sys
from collections import namedtuple

OFF, NEW, HEARD, WAITS, TALKS = "off", "new", "heard", "waits", "talks"
SAYS = {NEW: 1, HEARD: 2, WAITS: 2, TALKS: "message"}
IDEAS = {"sign": "a chip that talks does not care for a 1", "off": "a chip can be back at once",
         "sure": "a chip that has heard the other one does not care whether that one hears it",
         "answer": "a chip that waits says nothing about having heard the other one"}

# name: of this start    sure: the start of the other end that has said that it hears this one, or None    whose: the start of the other end that it takes messages from, or None
End = namedtuple("End", "is_ name whose ticks sure")
# ticks: that a chip which waits has still to see    late: how many a frame has seen
Frame = namedtuple("Frame", "to says name late")
State = namedtuple("State", "ends frames")


class Wrong(Exception):
    pass


def tidy(ends, frames):
    """The same state with the names 0, 1, 2 ... in the order in which they appear"""
    names = {0: {}, 1: {}}

    def short(end, name):
        return name if name is None else names[end].setdefault(name, len(names[end]))
    ends = [e._replace(name=short(i, e.name)) for i, e in enumerate(ends)]
    ends = tuple(e._replace(whose=short(1 - i, e.whose), sure=short(1 - i, e.sure)) for i, e in enumerate(ends))
    known = [f for f in frames if f.name in names[1 - f.to]]
    rest = sorted((f for f in frames if f.name not in names[1 - f.to]), key=lambda f: (f.to, f.name, str(f.says), f.late))
    return State(ends, frozenset(f._replace(name=short(1 - f.to, f.name)) for f in known + rest))


FIRST = State((End(NEW, 0, None, 0, None), End(NEW, 0, None, 0, None)), frozenset())


def steps(s, most, ticks=5, without=None):
    out, ends, frames = [], s.ends, s.frames

    def put(i, e):
        return ends[:i] + (e,) + ends[i + 1:]

    def fresh(i):
        return End(NEW, 1 + max([ends[i].name, ends[1 - i].whose or 0] + [f.name for f in frames if f.to != i] + [ends[1 - i].sure or 0]), None, 0, None)

    def wait(i, e):
        return put(i, e._replace(is_=TALKS) if not ticks else e._replace(is_=WAITS, ticks=ticks)), frames

    out.append(("tick", tuple(e._replace(ticks=max(0, e.ticks - 1)) for e in ends), frozenset(f._replace(late=f.late + 1) for f in frames if f.late < 2)))
    for i, e in enumerate(ends):
        out.append((f"{'AB'[i]} loses its power", put(i, fresh(i)._replace(is_=NEW if without == "off" else OFF, ticks=3)), frozenset(f for f in frames if f.to != i)))
        if e.is_ == OFF:
            if not e.ticks:
                out.append((f"{'AB'[i]} is back", put(i, e._replace(is_=NEW)), frozenset(f for f in frames if f.to != i)))
            continue
        if sum(f.to != i for f in frames) < most:
            out.append((f"{'AB'[i]} says {SAYS[e.is_]}", ends, frames | {Frame(1 - i, SAYS[e.is_], e.name, 0)}))
        if e.is_ == WAITS and not e.ticks:
            out.append((f"{'AB'[i]} has waited long enough", put(i, e._replace(is_=TALKS)), frames))
    for f in frames:
        i, e, left = f.to, ends[f.to], frames - {f}
        out.append((f"lost: {f.says} to {'AB'[i]}", ends, left))
        now, there = (ends, left), ends[1 - i]
        if e.is_ == NEW:
            if f.says == 1 or f.says == 2 and without != "answer":
                now = wait(i, e._replace(sure=f.name)) if f.says == 2 or without == "sure" else (put(i, e._replace(is_=HEARD)), left)
        elif e.is_ == HEARD:
            if f.says != 1:
                now = wait(i, e._replace(sure=f.name))
        elif e.is_ == TALKS:
            if f.says == 1 and without != "sign":
                if f.name == e.sure:
                    raise Wrong(f"{'AB'[i]} begins anew, but the other end did not")
                now = put(i, fresh(i)), left
            elif f.says == "message":
                if e.whose not in (None, f.name):
                    raise Wrong(f"{'AB'[i]} takes messages from two starts of the other end")
                if there.name == f.name and there.whose not in (None, e.name):
                    raise Wrong(f"{'AB'[i]} takes a message from one that listens to an older start of it")
                now = put(i, e._replace(whose=f.name)), left
        out.append((f"{'AB'[i]} hears {f.says}", now[0], left))
    return [(name, tidy(e, f)) for name, e, f in out]


def together(s):
    a, b = s.ends
    return a.is_ == b.is_ == TALKS and a.whose == b.name and b.whose == a.name


def ask(s, ticks, without, every):
    """From here on one wire works and no power is lost: A asks, B answers, on and on, with a tick after every so many. True if they find each other"""
    s = State(tuple(e._replace(is_=NEW, ticks=0) if e.is_ == OFF else e for e in s.ends), frozenset())
    for n in range(12 * every + 12):
        for name in ("A says", "B hears", "B says", "A hears") + ("tick",) * (n % every == 0):
            now = [t for what, t in steps(s, 2, ticks, without) if what.startswith(name)]
            s = now[0]
            for i, e in enumerate(s.ends):
                if e.is_ == WAITS and not e.ticks:
                    s = tidy(s.ends[:i] + (e._replace(is_=TALKS),) + s.ends[i + 1:], s.frames)
        if together(s):
            return True
    return False


def walk(most=2, ticks=5, without=None):
    """(states, None or the way to something wrong, states from which they do not find each other although one wire works again)"""
    came, todo = {FIRST: None}, [FIRST]
    for s in todo:
        try:
            nexts = steps(s, most, ticks, without)
        except Wrong as e:
            way = [str(e)]
            while came[s]:
                s, name = came[s]
                way.append(name)
            return len(came), way[::-1], None
        for name, t in nexts:
            if t not in came:
                came[t] = s, name
                todo.append(t)
    begin = {s._replace(frames=frozenset()) for s in came}
    return len(came), None, [s for s in begin if False in (ask(s, ticks, without, every) for every in (1, 2, 5))]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames", type=int, default=2, help="on the way at a time, in each direction")
    ap.add_argument("--ticks", type=int, default=5, help="to wait")
    ap.add_argument("--without", choices=IDEAS)
    a = ap.parse_args()
    states, way, stuck = walk(a.frames, a.ticks, a.without)
    print(f"{states:,} states:", "WRONG: " + "; ".join(way) if way else f"{len(stuck)} of them never find each other, such as {stuck[0]}" if stuck else "all right")
    return 1 if way or stuck else 0


if __name__ == "__main__":
    sys.exit(main())
