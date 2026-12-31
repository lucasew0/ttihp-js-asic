"""How soon may a device speak again? The longest time that a program can need for a message, worked out from its machine code.

An instruction of the byte-engine takes 5 clocks, a store 6 and a load 8 (`lib/cost.py`, measured on the Verilog), and a host that talks takes one clock in 64, so the longest way through a program is its longest time,
as aircraft makers work it out for their computers. The question here: all words of a message are waiting in the queue of the listening engine. The program may
be anywhere; perhaps it has just looked and seen nothing. How long until it has taken all of them and, if the listener wants it, started it again?

What is known on a way: where calls return to, whether the queue was empty when the program looked, and whether a word was the last one of the message. Every
other branch may go both ways, so the answer can be too long, never too short. A loop without a look at the queue needs a limit in `turns`."""

import os
import sys
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, *(os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach", "../kin", "../nfc", "../screen", "../shout", "../sing"))]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import CLOCK_NS, R  # noqa: E402,F401
from lib.cost import beside_host, clocks as cost  # noqa: E402

STATUS1, RX1, CTRL1 = R.eng(1, R.E_STATUS) & 255, R.eng(1, R.E_RXFIFO) & 255, R.eng(1, 0) & 255
SILENT = R.eng(2, 0x19) & 255            # teach/silence.py: 0 while the device speaks and for 137 us after
READY = 32                              # bit of STATUS: a word is there
SEEN = 6                                # clocks from the word's last bit until a look can see it, and from the last write until the listener listens

# An earlier message has been dealt with by then: that is what the pause is for.
# known: {register or ("m", address): ("back", address) | ("look", is a word there?)}, z: is the result 0 (None: either), waiting: words in the queue,
# taken: a word was just taken, so the next branch asks whether it was the last; turns: {head: visits since the last look}, flush: reads after the new start.
# flush < 0: it was silent for 137 us and the program clears away the rest of a broken-off message. No message can be waiting then: it takes less than 40 clocks
State = namedtuple("State", "pc known z waiting taken turns flush")


class NoLimit(Exception):
    """A loop that never looks at the queue, or looks and does not take"""


class Program:
    def __init__(self, code, names, restarts, turns=None, stay=()):
        """`restarts`: must the listening engine be started again after each message? `turns`: {head of a loop: how often it is passed between two looks at the
        queue, at most}.
        `stay`: loops whose body is all over the program, so they count until the next look"""
        self.code, self.names, self.restarts = code, names, restarts
        self.turns = {names[n]: k for n, k in (turns or {}).items()}

        self.last = {h: max(a for a, w in enumerate(code) if w >> 12 == 8 and self.jump(a, w) == h) for h in self.turns}
        self.last.update({names[n]: 511 for n in stay})
        self.stay = {names[n] for n in stay}

    @staticmethod
    def jump(a, w):
        return (a + 1 + (w & 255) - (w & 128) * 2) & 511

    def place(self, pc):
        return max(((a, n) for n, a in self.names.items() if a <= pc), default=(0, "start"))[1]

    def steps(self, s):
        """[(next state, clocks)], or None if the message is dealt with after this instruction"""
        w = self.code[s.pc]
        op, d, a, low = w >> 12, w >> 9 & 7, w >> 6 & 7, w & 255
        imm = (w & 63) - (w & 32) * 2
        known, turns = dict(s.known), dict(s.turns)
        pc, z, waiting, taken, flush = (s.pc + 1) & 511, None, s.waiting, s.taken, s.flush
        clocks = cost(w)
        if flush < 0 and (op == 10 or op == 6 and low != RX1):
            flush = 0

        def put(r, v):
            known.pop(r, None)
            if v and r:
                known[r] = v
        if op == 0:
            put(d, known.get(a) if w & 7 == 7 else None)
        elif op in (1, 2, 3, 14):
            put(d, None)
            z = s.z if op in (2, 3) else None
        elif op == 13:
            seen = known.get(d)
            put(d, None)
            if seen and seen[0] == "look" and low == READY:
                z = not seen[1]
        elif op == 4:
            put(d, known.get(("m", imm)) if a == 0 else None)
        elif op == 5:
            z = s.z
            if a == 0:
                put(("m", imm), known.get(d) if (known.get(d) or " ")[0] == "back" else None)
        elif op == 6:
            put(d, None)
            if low == STATUS1:
                if waiting < 0:                                 # before the message: there may be a word of an earlier one, and it will be taken
                    known.pop(d, None)
                    out = []
                    for there in (False, True):
                        out += self.arrive(s, [pc], known | {d: ("look", there)}, None, -1, "pending" if there else False, {}, flush, clocks)
                    return out
                put(d, ("look", waiting > 0))
                turns = {}
            elif low == SILENT:
                if waiting > 0 or taken is not False:
                    z = True
                else:
                    put(d, ("silent",))
            elif low == RX1:
                if flush > 0:
                    flush -= 1
                    if not flush:
                        return None
                elif waiting < 0:
                    taken = "asks" if self.restarts else False
                elif waiting:
                    waiting, taken = waiting - 1, True
                    if not waiting and not self.restarts:
                        return None
        elif op == 7:
            z = s.z
            if low == CTRL1 and s.waiting == 0 and s.flush == 0 and s.taken is None:
                flush = 4
            elif low == CTRL1 and s.waiting < 0:
                flush, taken = -1, False
        elif op == 8:
            cond = w >> 8 & 15
            there = self.jump(s.pc, w)
            if cond == 0:
                pc = there
            else:
                z = s.z
                if taken is True:                                       # the program asks whether that was the last word of the message
                    z, taken = waiting == 0, None if waiting == 0 else False
                if taken == "asks" and cond in (1, 2):          # an earlier message: if that was its last word the listener is started again
                    return [x for last in (True, False) for x in self.arrive(s, [there if last == (cond == 1) else pc], known, None, -1,
                                                                             "again" if last else False, turns, flush, clocks)]
                ways = [True, False] if z is None or cond not in (1, 2) else [bool(z) == (cond == 1)]
                if ("silent",) in known.values():               # beq: not silent (nor can it be if a message waits)
                    if cond != 1:
                        raise NoLimit(f"asks about silence in a new way at {self.place(s.pc)}")
                    known = {k: v for k, v in known.items() if v != ("silent",)}
                    return [x for t in ([True] if waiting > 0 else ways) for x in self.arrive(s, [there if t else pc], known, None, waiting, taken, turns, 0 if t else -1, clocks)]
                return self.arrive(s, [there if t else pc for t in ways], known, None if cond in (1, 2) else z, waiting, taken, turns, flush, clocks)
        elif op == 9:
            put(d, ("back", pc))
            pc, z = w & 511, s.z
        elif op == 10:
            to = known.get(a)
            if not to or to[0] != "back":
                raise NoLimit(f"a jump to somewhere at {self.place(s.pc)}")
            pc, z = to[1], s.z
        elif op == 11:
            raise NoLimit(f"waits for an event at {self.place(s.pc)}")
        elif op == 15 and w & 1:
            return []
        elif op == 15:
            z = s.z
        return self.arrive(s, [pc], known, z, waiting, taken, turns, flush, clocks)

    def arrive(self, s, places, known, z, waiting, taken, turns, flush, clocks):
        out = []
        for pc in places:
            # A loop that is left is forgotten (not by a call). Should the program come back to it without a look, that is a loop without an end for us
            t = {h: k for h, k in turns.items() if self.code[s.pc] >> 12 in (9, 10) or h in self.stay or not h <= s.pc <= self.last[h] or h <= pc <= self.last[h]}
            known = dict(known)
            if pc in self.turns:
                t[pc] = t.get(pc, 0) + 1
                if t[pc] > self.turns[pc]:
                    continue
            out.append((State(pc, frozenset(known.items()), z, waiting, taken, frozenset(t.items()), flush), clocks))
        return out

    def anywhere(self):
        """Every state in which the program can be. waiting = -1: nobody knows; taken = "pending", "asks", "again": it is busy
        with a word of an earlier message, or has not yet started the listener again after it"""
        first = State(0, frozenset(), None, -1, False, frozenset(), 0)
        seen, todo = {first}, [first]
        while todo:
            for n, _ in self.steps(todo.pop()) or []:
                if n not in seen:
                    seen.add(n)
                    todo.append(n)
        return seen

    def longest(self, words):
        """(clocks, [the way: (place, clocks until the end)]) for a message of so many words, from the worst place"""
        best, way = {}, {}
        starts = {s._replace(waiting=words, taken=False) for s in self.anywhere() if s.flush >= 0 and not s.taken}
        for start in starts:
            if start in best:
                continue
            stack, active = [(start, None)], set()
            while stack:
                s, after = stack.pop()
                if after is None:
                    if s in best:
                        continue
                    if s in active:
                        raise NoLimit(f"a loop without an end at {self.place(s.pc)}")
                    active.add(s)
                    after = self.steps(s)
                    if after is None:
                        best[s], way[s] = cost(self.code[s.pc]), None
                        active.discard(s)
                        continue
                    stack.append((s, after))
                    for n, _ in after:
                        if n in active:
                            raise NoLimit(f"a loop without an end at {self.place(n.pc)}")
                        if n not in best:
                            stack.append((n, None))
                else:
                    t, n = max(((best[n] + c, n) for n, c in after), default=(0, None), key=lambda x: x[0])
                    best[s], way[s] = t, n
                    active.discard(s)
        s = max(starts, key=best.get)
        total, path = best[s], []
        while s:
            here = self.place(s.pc)
            if not path or path[-1][0] != here:
                path.append((here, best[s]))
            s = way[s]
        return beside_host(total + 2 * SEEN + 12), path          # (12: shout starts the listener two instructions later)


def programs(lesson):
    """The programs that listen to a device, for a device that was taught (teach/lesson.py) -> [(name, Program)]"""
    import nfctag
    import screen
    import shout
    import sing
    count, listen = lesson.p.count, bool(lesson.listen)
    yield "screen", Program(*screen.image(count, listen), listen, dict(clear=2 * count))
    code, _, names = sing.image(lesson)
    yield "sing", Program(code, names, listen, dict(digit=4, clear=13, tail=6, third=34, bits=9, tone=16, marks=17, three=3))
    yield "nfc", Program(*nfctag.image(nfctag.SITE, list(nfctag.UID), count, listen), listen, dict(look=8, digit=4, figure=count, same=5, sum=16, over=1), stay=("look", "over"))
    yield "shout", Program(*shout.build(shout.SENDER, count=count, again=shout.AGAIN if listen else "", copies=shout.COPIES - 1, head=0xA000), listen, dict(keep=4, sum=7))

