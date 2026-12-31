"""The USB adapter of idea 95 in two halves: the first byte-engine speaks USB and nothing else, the second one looks after the unknown device.

  python aside/split.py moment SEED 0 4 [old]       like adapter/trials.py; `old`: one engine does both, as before
  python aside/split.py visit SEED 0 8 [old]        like adapter/desk.py
  python aside/split.py short SEED 0 4 [old]        the computer asks three short questions while the device begins to talk at any moment: how many INs get no answer?
                                                    (this weakness of idea 95 was found by another session of this project; a real computer asks three times)
  python aside/split.py rest SEED 0 4 [old]         how long does the device have to rest between two messages? Wrong ones of 60, for each rest

In the program of idea 95 the USB half has to look at the device again and again ("jal r6, drain" in ten places, each at a moment that USB can spare). Here these
looks are gone. The subroutine is the same one: the second engine finds it in the common memory and does nothing but call it."""

import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../adapter"), os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import adapter  # noqa: E402  (first: it sets the paths)
import desk  # noqa: E402
import trials  # noqa: E402
from adapter import R  # noqa: E402

SECOND = R.glob(0xB4)                                           # {start, address}: starts the second byte-engine there, or stops it

EAR = """
; ---- the second byte-engine lives here. Twice in a millisecond: does a message stand still in the middle?
ear:    jal  r6, drain
        in   r1, 0xB8
        shri r1, 15
        mov  r4, r5
        mov  r5, r1
        sub  r4, r1
        beq  ear
"""


def halves(program=adapter.PROGRAM):
    """The same program without the looks, and the piece that forgets a broken-off message handed to the second engine"""
    assert program.count("jal  r6, drain") == 10
    out = re.sub(r"jal  r6, drain[^\n]*", "", program)
    a, b = out.index("alive:  in   r2, EAR_BITS"), out.index("q9:     b    idle")
    still, out = out[a:b], out[:a] + "alive:\n" + out[b:]
    still = still.replace("alive:  ", "        ").replace("q9", "ear") + "        b    ear\n"
    return out + EAR + still


async def setup(h, program):
    await one(h, program)
    names = adapter.image(program)[1]
    if "ear" in names:
        await h.write(SECOND, 0x8000 | names["ear"])


one, adapter.setup = adapter.setup, setup


def use(program):
    """All parts of the bench take the program from here"""
    adapter.PROGRAM, adapter.image.__defaults__ = program, (program,)
    desk.Desk.__init__.__defaults__ = (program, *desk.Desk.__init__.__defaults__[1:])


class Patient(desk.Desk):
    """Asks an IN again that gets no answer, and counts it"""
    silent = 0

    def in_(self, ack=True, endpoint=0):
        for _ in range(3):
            a = super().in_(ack, endpoint)
            if a:
                return a
            self.silent += 1
            self.wait(5)
        raise desk.Trouble("three times no answer")


f, q = desk.partner.descriptor, desk.partner.request
SHORT = {"status": (q(0x80, 0, 0, 0, 2), b"\0\0"), "which configuration": (q(0x80, 8, 0, 0, 1), b"\1"), "a string that it hasn't": (f(3, 255), None)}


def session(kind, seed, i):
    p = trials.device("moment", seed, i)
    d = Patient(seed=f"{kind}/{seed}/{i}")
    d.plug_in()
    s = desk.Session(d, p)
    d.lose = 0
    return p, d, s, random.Random(f"{kind}/{seed}/{i}"), trials.keep(d), dict(vars(s.mail))


def two(d, s, r, now, mail, t, job):
    """The device says two messages, the first one t ns after the computer began to ask. None or what is wrong"""
    trials.back(d, now)
    vars(s.mail).update(mail, parts=[])
    d.wait(30)
    m, got = [s.p.message(r) for _ in range(2)], []
    over = s.device(m[1], r, s.device(m[0], r, d.b.ns + max(t, 100)) + s.pause)
    try:
        job()
        d.b.clock(max(0, int((over + 100_000 - d.b.ns) * 0.06)))
        while (x := d.ask()):
            got.append(x)
        return None if s.heard(got) == m else "messages"
    except (desk.Trouble, AssertionError) as e:
        return str(e)[:60]


def short(seed, i, step=2500):
    """(device, moments, moments with an IN that got no answer, what else is wrong)"""
    p, d, s, r, now, mail = session("short", seed, i)
    n, deaf, wrong = 0, 0, []
    for what, want in SHORT.values():
        t = 0
        while t < 200_000:
            d.silent = 0

            def job():
                got = d.read(what)
                desk.need(got == want, f"{got}")
            bad = two(d, s, r, now, mail, t + r.random() * step, job)
            n, deaf, wrong, t = n + 1, deaf + (d.silent > 0), wrong + [bad] * bool(bad), t + step
    return p, n, deaf, wrong


def rest(seed, i, n=60, rests=(20_000, 10_000, 5_000, 2_500, 1_250)):
    """(device, {rest in ns: wrong runs of n})"""
    p, d, s, r, now, mail = session("rest", seed, i)
    out = {}
    for ns in rests:
        s.pause = max(ns, 3 * p.period)
        out[round(s.pause)] = sum(bool(two(d, s, r, now, mail, r.uniform(0, 200_000), lambda: d.read(f(1, 18)))) for _ in range(n))
    return p, out


if __name__ == "__main__":
    kind, seed = sys.argv[1:3]
    program = adapter.PROGRAM if "old" in sys.argv else halves()
    use(program)
    print(len(adapter.assemble(re.sub(r"BUF\+(\d)", r"\1", program), consts={**{n: 0 for n in "BUF RING RING_END TABLE".split()}, **adapter.VAR, **adapter.typist.PORTS})[0]), "words of program,", adapter.image()[2], "parts may wait")
    good = total = 0
    for i in range(int(sys.argv[3]), int(sys.argv[4])):
        if kind in ("short", "rest"):
            p, *found = globals()[kind](seed, i)
            print(p.name, p.family, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", *found, flush=True)
            continue
        if kind == "visit":
            p, d = desk.Protocol(seed, i), desk.Desk(seed=f"{seed}/{i}")
            d.plug_in()
            wrong = [x for x in desk.visit(d, p, random.Random(f"{seed}/{i}")) if x]
            n = 3
        else:
            p, wrong, n, d = trials.trial(kind, seed, i)
            wrong = [wrong] if wrong else []
        good, total = good + (not wrong), total + n
        print(p.name, p.family, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", wrong or f"right, {n}", flush=True)
    if total:
        print(good, "devices right, with", total)
