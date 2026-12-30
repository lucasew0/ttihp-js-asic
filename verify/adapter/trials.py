"""The adapter where it is hard. For every kind: python adapter/trials.py KIND SEED 0 6 [without]

  rush      the computer sends messages without a pause to a device that listens. The chip has to say "not yet" until the last one is over
  torrent   the device never stops talking. Whole messages may be left out, but the numbers in the reports must say which ones
  rubbish   noise on the device's wires, or it is pulled out in the middle of a message; from the next message on everything is right
  swap      a device is pulled out in the middle of a message and another one plugged in, or a driver waits for something that never comes. The computer sends
            the next driver, and everything is right at once
  moment    the device begins at every moment of what the computer does just then: sends words, asks for reports, reads a descriptor, right behind the
            keep-alive. Every answer must come in time and both messages must arrive"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../hear")]

import adapter  # noqa: E402
from desk import MS, Desk, Session, Trouble, levels, need, partner  # noqa: E402
from computer import noise  # noqa: E402
from hear import check  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402

KEY = dict(rush="tx", torrent="rx", rubbish="rx", moment="rx", swap="rx")


def device(kind, seed, i):
    """The i-th protocol in which the device talks (or listens, for `rush`). None of which the proof (hear/) says that its driver can mishear it"""
    k = 16 * (i // 7) + i % 7 + (8 if KEY[kind] == "tx" else 0)
    while True:
        p = Protocol(seed, k, {"rush": (1500, 4000), "moment": (40, 120)}[kind] if kind in ("rush", "moment") and i % 2 else (40, 4000))
        if p.dir == "tx" or check(p, Lesson(p), limit=5).word != "refuted":
            return p
        seed += "+"


def rush(s, r, n=6):
    d, p, cuts, said = s.d, s.p, [], []
    since = d.b.ns
    for _ in range(n):
        m = p.message(r)
        first, *rest = adapter.reports(s.talk.say(s.lesson.send(m)))
        d.write_report(first)
        cuts.append(d.taken)
        for x in rest:
            d.write_report(x)
        said.append(m)
        if not s.talk.ends:                                     # a program that never halts can't say when it is done
            d.until(d.b.ns + s.talk.lasts(s.lesson.send(m)))
    d.until(d.b.ns + 2 * p.wave(said[-1], r)[-1][0] + 40 * p.period)
    cuts = [since] + cuts[1:] + [d.b.ns]
    # (the first words of a message are taken when the one before it is over)
    for m, a, b in zip(said, cuts, cuts[1:]):
        before, waves = s.sent(a)
        waves = [[e for e in w if e[0] <= b] for w in waves]
        wire = 1 if p.lanes > 1 else 0
        need(before[wire] == p.rest[wire], "not at rest between two messages")
        if wire:
            waves[0].insert(0, (0.0, before[0]))
            waves[2].insert(0, (0.0, before[2]))
        bad = p.judge(m, *waves)
        need(not bad, bad)
    return n


def talks(s, r, n, pause):
    """The device says n messages, one after another"""
    t, said = s.d.b.ns + 20_000 + r.random() * 1000, []
    for _ in range(n):
        m = s.p.message(r)
        t = s.device(m, r, t) + s.pause + pause(r)
        said.append(m)
    return t, said


def torrent(s, r):
    n = 60 if s.p.pulse > 1000 else 400
    t, said = talks(s, r, n, lambda r: r.uniform(0, 6e4))
    heard = []
    for x in s.d.until(t + 60 * MS, every=8):
        words = s.mail.take(x)
        if words:
            number = (s.mail.next[0] - 1 - s.talk.number) % 2048
            need(number < n and s.lesson.got(words) == said[number], f"message {number} is not what the device said")
            heard.append(number)
    need(heard == sorted(set(heard)), "wrong order")
    need(len(heard) >= 5 // (s.talk.count // s.talk.part), f"only {len(heard)}")
    need(s.mail.lost >= heard[-1] + 1 - len(heard), "messages are missing and nobody says so")
    return len(heard)


def rubbish(s, r, n=4):
    d, p = s.d, s.p
    for _ in range(3):
        if r.random() < 0.5:
            plan = noise(p, r, d.b.ns + 2000)
        else:
            w = p.wave(p.message(r), r)
            w = w[:r.randrange(1, len(w))]
            plan = [(d.b.ns + 2000 + max(0, x), v) for x, v in w] + [(d.b.ns + 2001 + w[-1][0], p.rest)]
        d.b.plan, d.b.at = [(t, levels(v)) for t, v in plan], 0
        s.heard(d.until(plan[-1][0] + 12 * MS))                 # whatever it made of that
        t, said = talks(s, r, n, lambda r: r.uniform(1, 2) * MS * s.talk.count // s.talk.part)
        got = s.heard(d.until(t + 10 * MS))
        need(got == said, f"{len(got)} messages of {n}, or wrong ones")
    return 3 * n


def swap(s, r, n=6):
    d = s.d
    for _ in range(n):
        d.lag = r.choice((0, 0, 1, 3)) * MS
        p = s.p                                                 # what the old one leaves behind
        if p.dir == "both":
            s.say(s.lesson.send(p.message(r)))                  # and nobody asks
        if p.dir != "tx":
            w = p.wave(p.message(r), r)
            w = w[:r.randrange(1, len(w))]
            d.b.plan, d.b.at = [(d.b.ns + 2000 + max(0, x), levels(v)) for x, v in w], 0
            d.until(d.b.ns + 2000 + w[-1][0] + r.uniform(0, 4) * MS)
        while True:
            q = Protocol(f"swap/{r.random()}", r.randrange(16), (60, 4000))
            try:
                s = Session(d, q)
                break
            except ValueError:
                pass
        for _ in range(2):
            bad = s.message(r)
            need(not bad, f"{p.family} {p.dir}, then {q.name} {q.family} {q.dir}: {bad}")
    return n


def keep(d):
    return d.b.sim.snapshot(), dict(vars(d)), d.b.n, d.b.ui, d.b.device, list(d.line), len(d.b.out)


def back(d, k):
    d.b.sim.restore(k[0])
    vars(d).update(k[1])
    d.b.n, d.b.ui, d.b.device, d.line = k[2], k[3], k[4], list(k[5])
    del d.b.out[k[6]:]


def moment(s, r, step=2500, only=("words", "frame", "read")):
    d, p, wrong, n = s.d, s.p, [], 0
    d.lose = 0

    def words():
        d.write_report(adapter.reports([adapter.NOTHING] * 2)[0])

    def frame():
        for rest in (0, 8, 0):
            d.idle_pulse(rest)
            early(d.ask())
            d.wait(10)

    def read():
        need(d.read(partner.descriptor(1, 18)) == adapter.DEVICE_DESC, "descriptor")
    got = []

    def early(x):
        if x:
            got.append(x)
    now, mail = keep(d), dict(vars(s.mail))
    for what, job in ((n, dict(words=words, frame=frame, read=read)[n]) for n in only):
        t0 = d.b.ns
        job()
        length = d.b.ns - t0
        t = -20_000.0
        while t < length:
            back(d, now)
            vars(s.mail).update(mail, parts=[])
            got.clear()
            d.wait(30)
            m1, m2 = p.message(r), p.message(r)
            over = s.device(m1, r, d.b.ns + 20_000 + t + r.random() * step)
            over = s.device(m2, r, over + s.pause)
            n += 1
            try:
                job()
                d.b.clock(max(0, int((over + 100_000 - d.b.ns) * 0.06)))
                while (x := d.ask()):
                    got.append(x)
                heard = s.heard(got)
                need(heard == [m1, m2], f"heard {len(heard)}")
            except (Trouble, AssertionError) as e:
                wrong.append((what, round(t), str(e)[:60]))
            t += step
        back(d, now)
    need(not wrong, f"{len(wrong)} of {n}: {wrong[:3]}")
    return n


def trial(kind, seed, i, without=None, lose=0.1, more={}, **k):
    """(protocol, None or what is wrong, how many)"""
    p = device(kind, seed, i)
    d = Desk(adapter.program_without(without) if without else adapter.PROGRAM, f"{kind}/{seed}/{i}", **k)
    d.lose = lose
    try:
        d.plug_in()
        s = Session(d, p)
        n = globals()[kind](s, random.Random(f"adapter/{kind}/{seed}/{i}"), **more)
        need(not d.b.foul and not d.clash, "a wire that isn't ours, or two transmitters on the bus")
        return p, None, n, d
    except ValueError as e:
        return p, f"no program: {e}", 0, d
    except (Trouble, AssertionError) as e:
        return p, str(e)[:200] or "?", 0, d


if __name__ == "__main__":
    kind, seed, a, b = *sys.argv[1:3], int(sys.argv[3]), int(sys.argv[4])
    good = total = 0
    for i in range(a, b):
        p, wrong, n, d = trial(kind, seed, i, (sys.argv + [None])[5], more=dict(step=float(os.environ.get("STEP", "2500"))) if kind == "moment" else {})
        good, total = good + (not wrong), total + n
        print(kind, p.name, p.family, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", wrong or f"right, {n}", "slowest", round(max(d.turnaround, default=0), 2), "not yet", d.naks, flush=True)
    print(kind, good, "right of", b - a, "with", total)
