"""python paths/rules.py [--pins A B] [-w W] [-m M] [--wander STEPS]          the rules of ANY CABLE (verify/cable), and every path they allow

One direction of the link at a time. The other one shares frames with it, but no rule of the one looks at the other, and here any frame may get
lost at any time. The messages are counted 0, 1, 2 ... without end; a state holds them relative to the next one the host will get, so a finite
number of states covers an endless talk. Only the program's own comparisons go through the numbers in the frames, which begin again after `m`.

  who      "ask": the messages come from the asking chip, in its questions, and the answers say what has arrived. "answer": the other way round
  pins     of the asking chip, of the answering chip. Any one may hear any other one: cables are pulled and plugged elsewhere
  w, m     messages under way at most, numbers (the program: 4 and 32)
  patient  whoever gives up waiting has waited until nothing of that talk is on the way any more. The only thing taken for granted about time"""

import argparse
import random
import time
from collections import namedtuple

WAITS, DONE = "waits", "done"

# lo     the first message not known to have arrived     tx    from there on: WAITS, DONE or the pin that has it
# rx     for each of the w places, from the next one for the host on, the message lying there or None
# ques   for each asking pin what it carries (a message, None) and the pins that can still hear it; or None
# answ   for each answering pin the pin it answers and what it carries; or None
State = namedtuple("State", "lo tx rx ques answ")


class Wrong(Exception):
    pass


class Model:
    def __init__(self, who="ask", pins=(2, 2), w=2, m=8, patient=True, without=None, old=None):
        self.asks, self.pins, self.w, self.m, self.patient, self.without = who == "ask", pins, w, m, patient, without
        self.old = old or m // 2                                # as far ahead as this and further: not ahead, but from before
        self.first = State(0, (), (None,) * w, (None,) * pins[0], (None,) * pins[1])

    # What the program does with the messages. Each returns the new (lo, tx) or rx

    def back(self, lo, tx, pin):
        """Its message goes to another wire"""
        return tx if self.without == "return" else tuple(WAITS if x == pin else x for x in tx)

    def arrived(self, s, pin, said):
        """The other end says that message `said` has arrived there"""
        lo, tx = s.lo, s.tx
        if said is None or pin not in tx:
            return lo, tx
        i = tx.index(pin)
        if (lo + i - said) % self.m and self.without != "compare":
            return lo, tx
        if lo + i >= 0 and s.rx[(lo + i) % self.w] != lo + i:
            raise Wrong("a message is taken for arrived that is not there")
        tx = tx[:i] + (DONE,) + tx[i + 1:]
        while tx and tx[0] == DONE:
            lo, tx = lo + 1, tx[1:]
        return lo, tx

    def take(self, rx, n):
        """Message n has come. (what lies there now, what to say)"""
        if n is None:
            return rx, None
        d = n % self.m                                          # the next one for the host is 0
        if d < self.w:
            return rx[:d] + (n,) + rx[d + 1:], n
        return (rx, None) if d < self.old else (rx, n)       # no room, or an old one again

    def load(self, lo, tx, pin, rest=False):
        """[(message, tx)] for the next frame: the one it has, else the first that waits. A wire that is only tried may `rest` and carry nothing"""
        if pin in tx:
            return [(lo + tx.index(pin), tx)]
        out = [(None, tx)] if rest or WAITS not in tx else []
        if WAITS in tx:
            i = tx.index(WAITS)
            out.append((lo + i, tx[:i] + (pin,) + tx[i + 1:]))
        return out

    # What can happen

    def silence(self, answ, p):
        return tuple(None if x and x[0] == p else x for x in answ)

    def ask(self, s, p, carries):
        """A pin that talks does not hear: what was on the way to it is gone"""
        ques = s.ques[:p] + ((carries, tuple(range(self.pins[1]))),) + s.ques[p + 1:]
        return s._replace(ques=ques, answ=self.silence(s.answ, p))

    def steps(self, s):
        """[(name, pins, next state)]"""
        out = []
        if len(s.tx) < self.w:
            out.append(("host gives", (), s._replace(tx=s.tx + (WAITS,))))
        if s.rx[0] is not None:
            if s.rx[0]:
                raise Wrong(f"the host gets message {s.rx[0]:+} for the next one")

            def less(n):                                        # how old something very old is does not matter, only its number
                return None if n is None else n - 1 if n > -2 * self.m else n - 1 + self.m
            out.append(("host takes", (), State(s.lo - 1, s.tx, tuple(map(less, s.rx[1:])) + (None,), tuple(x and (less(x[0]), x[1]) for x in s.ques),
                                                tuple(x and (x[0], less(x[1])) for x in s.answ))))
        for p in range(self.pins[0]):
            t = s
            if self.asks:
                t = t._replace(tx=self.back(t.lo, t.tx, p))
            if self.patient:
                t = t._replace(ques=t.ques[:p] + (None,) + t.ques[p + 1:], answ=self.silence(t.answ, p))
            out.append(("asker gives up", (p,), t))             # and may ask again later:
            if s.ques[p] is None or not self.patient:
                for n, tx in self.load(s.lo, s.tx, p, True) if self.asks else [(None, s.tx)]:
                    out.append(("asks", (p,), self.ask(s._replace(tx=tx), p, n)))
            for q in range(self.pins[1]):
                if s.answ[q] and s.answ[q][0] == p:
                    says = s.answ[q][1]
                    if self.asks:
                        lo, tx = self.arrived(s, p, says)
                        for n, tx in self.load(lo, tx, p):
                            out.append(("asker hears", (p, q), self.ask(s._replace(lo=lo, tx=tx), p, n)))
                    else:
                        rx, n = self.take(s.rx, says)
                        out.append(("asker hears", (p, q), self.ask(s._replace(rx=rx), p, n)))
                    if not (s.tx if self.asks else any(x is not None for x in s.rx)):       # it has only just begun and does not listen yet
                        out.append(("asker ignores", (p, q), self.ask(s, p, None)))
        for q in range(self.pins[1]):
            t = s
            if not self.asks:
                t = t._replace(tx=self.back(t.lo, t.tx, q))
            if self.patient:
                t = t._replace(answ=t.answ[:q] + (None,) + t.answ[q + 1:])
            out.append(("answerer gives up", (q,), t))
            for p in range(self.pins[0]):
                if not s.ques[p] or q not in s.ques[p][1]:
                    continue
                says = s.ques[p][0]
                deaf = tuple(x and (x[0], tuple(y for y in x[1] if y != q)) for x in s.ques)
                if self.asks:
                    rx, n = self.take(s.rx, says)
                    ends = [(s.lo, s.tx, rx, n)]
                else:
                    lo, tx = self.arrived(s, q, says)
                    ends = [(lo, tx, s.rx, n) for n, tx in self.load(lo, tx, q)]
                for lo, tx, rx, n in ends:
                    out.append(("answerer hears", (p, q), State(lo, tx, rx, deaf, s.answ[:q] + ((p, n),) + s.answ[q + 1:])))
                if not (any(x is not None for x in s.rx) if self.asks else s.tx):
                    out.append(("answerer ignores", (p, q), s._replace(ques=deaf, answ=s.answ[:q] + ((p, None),) + s.answ[q + 1:])))
        return out


    def situation(self, s, name, pins, t):
        """In words what the program meets in this step: every kind of thing that can happen to it"""
        if name.startswith("host") or "ignores" in name or not pins:
            return name
        i = len(pins) - 1 if name.startswith("answerer") else 0
        me, sends = pins[i], name.startswith("answerer") != self.asks
        words = [name]
        has = s.lo + s.tx.index(me) if me in s.tx else None
        if "gives up" in name:
            if not sends:
                return name + ", gets"
            return f"{name}, sends, {'with a message' if has is not None else 'without'}"
        if "hears" in name:
            says = s.answ[pins[1]][1] if name.startswith("asker") else s.ques[pins[0]][0]
            if not sends:
                if says is None:
                    words.append("gets nothing")
                else:
                    d = says % self.m
                    words.append("gets " + ("one that lies here" if d < self.w and s.rx[d] is not None else "the next one" if not d else "a later one" if d < self.w
                                            else "one without room" if d < self.old else "an old one"))
            else:
                words.append("told " + ("nothing" if says is None else "of something, sends none" if has is None else "of another one" if (has - says) % self.m
                                        else "of its own" + (", an older one is open" if t.lo == s.lo else "")))
        if sends:
            now = t.lo + t.tx.index(me) if me in t.tx else None
            left = any(x == WAITS for x in s.tx)
            words.append("sends " + ("nothing" + (", one waits" if left else "") if now is None else "it again" if now == has else "the first that waits"))
        return ", ".join(words)


def walk(model, most=10 ** 7, good=(0, 0), kinds=None):
    """Every state that can be reached. (states, steps, None or (what is wrong, the way there), states from which one good wire can not bring the next message)"""
    came, todo, steps, back, live = {model.first: None}, [model.first], 0, {}, []
    for s in todo:                                              # grows while we go through it: shortest ways first
        try:
            nexts = model.steps(s)
        except Wrong as e:
            way = [str(e)]
            while came[s]:
                s, name, pins = came[s]
                way.append(" ".join([name, *map(str, pins)]))
            return len(came), steps, way[::-1], None
        for name, pins, t in nexts:
            steps += 1
            if kinds is not None:
                kinds[model.situation(s, name, pins, t)] += 1
            if t not in came:
                came[t] = s, name, pins
                todo.append(t)
            if name == "host takes":
                live.append(s)
            elif name != "host gives" and ("hears" not in name or pins == good):
                back.setdefault(t, []).append(s)
        if len(came) > most:
            return len(came), steps, None, None
    seen, todo = set(live), list(set(live))
    for s in todo:
        for t in back.get(s, ()):
            if t not in seen:
                seen.add(t)
                todo.append(t)
    return len(came), steps, None, [s for s in came if s.lo + len(s.tx) > 0 and s not in seen]


def wander(model, steps, seed=0):
    """Too many states to see them all: a random way through them. None, or (what is wrong, after how many steps)"""
    r, s = random.Random(seed), model.first
    dull, turn = ("host gives",), 0
    for i in range(steps):
        try:
            nexts = model.steps(s)
        except Wrong as e:
            return str(e), i
        if i % 200 == 0:                                        # for a while one kind of step is rare: a slow host, a dead wire, no time-outs
            dull, turn = r.sample(("host gives", "host takes", "asker gives up", "answerer gives up", "asks", "asker hears", "answerer hears"), 2), r.randrange(model.pins[1])
        lively = [x for x in nexts if x[0] not in dull and turn not in x[1][1:]]
        s = r.choice(lively if lively and r.random() < 0.98 else nexts)[2]
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pins", type=int, nargs=2, default=(2, 2))
    ap.add_argument("-w", type=int, default=2)
    ap.add_argument("-m", type=int, nargs="+", default=[8])
    ap.add_argument("--old", type=int, help="numbers this far ahead are taken for old ones (half of them)")
    ap.add_argument("--impatient", action="store_true")
    ap.add_argument("--without", choices=("return", "compare"))
    ap.add_argument("--wander", type=int, metavar="STEPS", help="a random way instead of every one")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    for who in ("ask", "answer"):
        for m in a.m:
            if a.wander:
                print(f"{who}: {a.pins[0]} pins and {a.pins[1]}, {a.w} under way, {m} numbers, {a.wander:,} steps at random:",
                      wander(Model(who, tuple(a.pins), a.w, m, not a.impatient, a.without, a.old), a.wander, a.seed) or "all right", flush=True)
                continue
            t = time.time()
            states, steps, wrong, stuck = walk(Model(who, tuple(a.pins), a.w, m, not a.impatient, a.without, a.old))
            print(f"{who}: {a.pins[0]} pins and {a.pins[1]}, {a.w} under way, {m} numbers: {states:,} states, {steps:,} steps, {time.time() - t:.0f} s;",
                  f"WRONG after {len(wrong) - 1} steps" if wrong else "too many" if stuck is None else f"{len(stuck)} of them stuck" if stuck else "all right", flush=True)
            if wrong:
                print("   ", "; ".join(wrong))
            elif stuck:
                print("   ", stuck[0])


if __name__ == "__main__":
    main()
