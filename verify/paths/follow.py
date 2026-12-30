"""The model of `rules.py` beside the two chips. Whenever a byte-engine has seen to a wire, its memory is read, and the model must have a step,
or two, that leads exactly there; what a chip hears must have been said by the other one and must not be over by then. The first step without a
rule stops the walk (`Objection`), long before a host might notice.

The full size: four pins to an end, four messages under way, 32 numbers; one model for each direction. What the model can not see (which pin of
the other end was heard) it keeps open: it holds every state that fits."""

import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../cable")]

from link import FILES, Link  # noqa: E402  (first: it sets the paths)
from cable import FIRMWARE, image  # noqa: E402
from lib.sim import Sim  # noqa: E402
from rules import DONE, WAITS, Model, Wrong  # noqa: E402

MARKS = "served", "next", "late", "good", "send"
SIZE, NUMBERS = 4, 32


class Objection(Exception):
    pass


class Direction:
    """One direction, with every state it may be in"""
    def __init__(self, who):
        self.asks, self.model, self.count, self.data = who == "ask", Model(who, (4, 4), SIZE, NUMBERS), 0, {}
        self.states, self.most, self.met, self.open = {self.model.first}, 1, collections.Counter(), []

    def go(self, name, pin=None, number=False):
        """The step `name` of a pin, for "answerer hears" the pair (asked, answering). `number`: what it has read there, None for nothing"""
        def fits(s, pins):
            if pin is not None and pins != pin and pins[:1] != (pin,):
                return False
            if number is False:
                return True
            said = s.ques[pins[0]][0] if name.startswith("answerer") else s.answ[pins[1]][1]
            return said is number if None in (said, number) else (said + self.count - number) % NUMBERS == 0
        out = {}
        for s in self.states:
            try:
                out.update((t, self.model.situation(s, n, pins, t)) for n, pins, t in self.model.steps(s) if n == name and fits(s, pins))
            except Wrong as e:
                raise Objection(str(e)) from None
        if not out:
            raise Objection(f"{name} {'' if pin is None else pin} {'' if number is False else number}: no rule for it")
        self.open.append(out)
        self.states, self.most = set(out), max(self.most, len(out))

    def settle(self):
        """Note what it was, now that the memory has told"""
        if self.open:
            self.open[-1] = {t: k for t, k in self.open[-1].items() if t in self.states}
            for out in self.open:
                kinds = set(out.values())
                self.met[kinds.pop() if len(kinds) == 1 else "not clear"] += 1
            self.open = []

    def must(self, fits, what):
        self.states = {s for s in self.states if fits(s)}
        if not self.states:
            raise Objection(what)


class Watched(Link):
    """A link with the model beside it"""
    def __init__(self, *args, **k):
        self.on = False
        super().__init__(*args, **k)
        self.watch()

    def make(self):
        return Sim(FILES + [os.path.join(HERE, "watch.v")], "watch_top")

    def watch(self):
        """From here on: nothing has been said yet"""
        n, s = self.a.names, self.sim
        for i, m in enumerate(MARKS):
            setattr(s, f"mark{i}", n[m])
        self.peek = [n[x] for x in ("BS", "HS", "RN", "H")] + list(range(n["TXS"], n["TXS"] + 12)) + list(range(n["RXS"], n["RXS"] + 12)) + [n["WIRES"] + 8 * e + i for i in (0, 5, 6) for e in range(4)] + [n["NEW"]]
        self.ways = Direction("ask"), Direction("answer")
        self.serves, self.events = 0, {"a": [], "b": []}
        self.last = {x: self.memory(x) for x in "ab"}
        s.settle()
        self.seen = {"a": s.at_a, "b": s.at_b}
        self.on = True

    def memory(self, chip):
        s, out, get = self.sim, [], "mem_" + chip
        for a in self.peek:
            s.peek = a
            s.settle()
            out.append(getattr(s, get))
        return out

    def tick(self, n):
        s = self.sim
        if not self.on:
            return s.clocks(n)
        while n:
            n -= s.quiet(n)
            for chip in "ab":
                at = getattr(s, "at_" + chip)
                if at != self.seen[chip]:
                    self.seen[chip] = at
                    self.mark(chip, MARKS[at & 7], (getattr(s, "r6_" + chip) - self.a.names["WIRES"]) / 8)

    def mark(self, chip, name, pin):
        if pin not in range(4) and name != "next":
            raise Objection(f"clock {self.n}, chip {chip}: there is no wire {pin}")
        pin = int(pin)
        if name in ("late", "good", "send"):
            now = self.memory(chip)
            h = now[3] if name == "good" else None
            if h is not None and h & 63 == 1 and not now[-1]:
                raise Objection(f"clock {self.n}, chip {chip}: begins anew")
            self.events[chip].append((name, h if name != "good" or not now[-1] else h | 0x10000))
            return
        before, now = self.last[chip], self.memory(chip)
        self.last[chip] = now
        ask, answer = self.ways
        sends, gets = (ask, answer) if chip == "a" else (answer, ask)
        who, events, self.events[chip] = "asker" if chip == "a" else "answerer", self.events[chip], []
        try:
            if name == "served":
                self.serves += 1
                for i, (what, h) in enumerate(events):
                    if what == "late":
                        for d in self.ways:
                            d.go(who + " gives up", pin)
                        if chip == "a" and events[-1][0] == "send":
                            for d in self.ways:
                                d.go("asks", pin)
                    elif what == "good":
                        there, new = h >> 14 & 3, h >> 16
                        if chip == "a" and there != pin:
                            raise Objection(f"pin {pin} takes an answer for pin {there}")
                        says = h & 31 if h & 32 else None, h >> 6 & 31 if h >> 11 & 1 else None           # a message, what has arrived
                        for d in self.ways:
                            d.go(who + (" ignores" if new else " hears"), pin if chip == "a" else (there, pin), says[0 if d is gets else 1])
            else:
                if now[1] != before[1]:                         # a new message from the host: remember it
                    place = 4 + before[1] % SIZE
                    sends.go("host gives")
                    sends.data[len(sends.data)] = now[place + 4], now[place + 8]
                if now[2] != before[2]:
                    gets.go("host takes")
                    gets.count += 1
            self.compare(chip, sends, gets, now)
            if events and events[-1][0] == "send":
                self.speed(chip, pin, now)
            for d in self.ways:
                d.settle()
        except Objection as e:
            raise Objection(f"clock {self.n}, chip {chip}, pin {pin}, {name} {events}: {e}") from None

    def speed(self, chip, pin, now):
        """The rules of `speeds.py`"""
        div, says, ceil = getattr(self.sim, "div_" + chip) >> 8 * pin & 255, now[32 + pin] >> 12 & 3, now[36 + pin]
        if div not in (1, 2, 4, 8, 16, 32):
            raise Objection(f"speed {div}")
        if chip == "a" and (says == 1 and ceil >= div or says == 2 and ceil != 2 * div):
            raise Objection(f"it wants to go {'faster' if says == 1 else 'slower'} from {div}, and the ceiling is {ceil}")

    def compare(self, chip, sends, gets, now):
        """The chip's memory against every state"""
        bs, hs, rn = now[:3]
        txs, rxs, slots = now[4:16], now[16:28], now[28:32]
        at = self.a.names["TXS"]
        c = sends.count

        def tx(s):
            if (s.lo + c - bs) % NUMBERS or (s.lo + len(s.tx) + c - hs) % NUMBERS:
                return False
            want, pins = [0] * SIZE, [0] * 4
            for i, x in enumerate(s.tx):
                n = s.lo + c + i
                if x != DONE:
                    want[n % SIZE] = n % NUMBERS | 0x20 | (0x100 if x == WAITS else 0x200)
                    if (txs[n % SIZE + 4], txs[n % SIZE + 8]) != sends.data[n]:
                        return False
                    if x != WAITS:
                        pins[x] = at + n % SIZE
            return txs[:4] == want and slots == pins
        sends.must(tx, "its messages to send are not where a rule would have them")
        c2 = gets.count

        def rx(s):
            for i, n in enumerate(s.rx):
                k = (c2 + i) % SIZE
                if (n is not None) != (rxs[k] > 0) or n is not None and (rxs[k + 4], rxs[k + 8]) != gets.data[n + c2]:
                    return False
            return c2 % NUMBERS == rn % NUMBERS
        gets.must(rx, "the messages that have arrived are not where a rule would have them")


def places():
    """{address: the instruction there} of the program"""
    out, at = {}, 0
    for text in FIRMWARE.splitlines():
        text = text.split(";")[0].split(":")[-1].split()
        if text == [".space"]:
            at = image(0)[2]["main"]
        elif text:
            out[at] = " ".join(text)
            at += 1 + (text[0] == "li")
    return out
