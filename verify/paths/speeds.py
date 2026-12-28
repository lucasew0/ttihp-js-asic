"""python paths/speeds.py            the rules by which one wire of ANY CABLE (verify/cable) finds its speed, and every path they allow

The asking end decides: "slower" after many lost frames, "faster" as long as it is below the best speed that has not failed yet (its ceiling).
It says so in a question, and both change after the answer. When that very question or answer gets lost, the two ends may be at different
speeds. Three times without an answer: back to the slowest. Speeds are clocks to a tick, 1 to 32; small is fast.

  first   the program as it was published with patch 54
  zero    with a first repair: a speed of 0 is refused
  above   as it is now: "faster" only if the ceiling is really above"""

import collections
import sys

SLOWEST = 32
Wire = collections.namedtuple("Wire", "div ceil fail says other_div ques answ")       # says, ques, answ: -1 slower, 1 faster, 0 as it is; ques and answ with their speed


def change(div, says, rule):
    new = div * 2 if says < 0 else div // 2 if says > 0 else div
    return div if rule == "zero" and new == 0 else new


def steps(w, rule):
    """[(name, next state)]. Lost frames need no step of their own: nobody hears them"""
    out = []

    def ask(name, w):
        out.append((name, w._replace(ques=(w.div, w.says), answ=None)))
    if w.answ == w.div:                                         # the asking end hears an answer
        v = w._replace(fail=0, div=change(w.div, w.says, rule), says=0)
        if v.div < SLOWEST:
            ask("hears, too many lost", v._replace(ceil=v.div * 2, says=-1))
        ask("hears", v)
        if (v.ceil < v.div) if rule == "above" else (v.ceil != v.div):
            ask("hears, faster", v._replace(says=1))
        elif v.div // 2:
            ask("hears, tries for more", v._replace(ceil=v.div // 2))
    v = w._replace(says=0, fail=min(w.fail + 1, 4), ques=None, answ=None)       # it gives up
    if v.fail == 3:
        v = v._replace(ceil=min(SLOWEST, v.div * 2), div=SLOWEST)
    ask("gives up", v)
    if w.ques and w.ques[0] == w.other_div:                     # the answering end
        out.append(("other hears", w._replace(ques=None, answ=w.other_div, other_div=change(w.other_div, w.ques[1], rule))))
    out.append(("other gives up", w._replace(other_div=SLOWEST, answ=None)))
    return out


def walk(rule):
    """(states, {what is wrong: the shortest way there})"""
    first = Wire(SLOWEST, 1, 3, 0, SLOWEST, None, None)
    came, wrong = {first: None}, {}

    def way(s):
        out = []
        while came[s]:
            s, name = came[s]
            out.append(f"{name} ({s.div}, ceiling {s.ceil})")
        return out[::-1]
    todo, back, live = [first], collections.defaultdict(list), []
    for s in todo:
        for name, t in steps(s, rule):
            if name == "hears, faster" and s.ceil >= t.div:
                wrong.setdefault("faster although the ceiling is not above", way(s) + [name])
            if t not in came:
                came[t] = s, name
                if t.div not in (1, 2, 4, 8, 16, 32):
                    wrong.setdefault(f"speed {t.div}", way(t))
                    continue
                todo.append(t)
            back[t].append(s)
            if name.startswith("hears"):
                live.append(s)
    seen, todo = set(live), list(set(live))
    for s in todo:
        for t in back[s]:
            if t not in seen:
                seen.add(t)
                todo.append(t)
    stuck = [s for s in came if s not in seen and s.div]
    if stuck:
        wrong["never an answer again"] = way(stuck[0])
    return len(came), wrong


if __name__ == "__main__":
    for rule in sys.argv[1:] or ("first", "zero", "above"):
        states, wrong = walk(rule)
        print(f"{rule}: {states} states,", "all right" if not wrong else "")
        for what, way in wrong.items():
            print(f"  {what}, after {len(way)} steps: {'; '.join(way)}")
