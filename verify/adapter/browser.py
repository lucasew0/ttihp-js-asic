"""python adapter/browser.py SEED 0 4: page.html in a real Chromium, with the simulated chip behind it.

Only `navigator.hid` is ours (browser.js): the machine that runs this has no USB port to plug a simulation into. That a kernel hands the same reports over
unchanged is what kernel.py shows."""

import json
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import adapter  # noqa: E402
from desk import MS, Desk, Session, partner  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402


def trial(seed, i, n=3):
    """(protocol, None or what is wrong)"""
    p, r = Protocol(seed, i), random.Random(f"browser/{seed}/{i}")
    s = Session.__new__(Session)
    s.p, s.lesson = p, Lesson(p)
    s.talk = adapter.Talk(s.lesson)
    s.d = d = Desk(seed=f"browser/{i}")
    d.plug_in()
    said, answers = [p.message(r) for _ in range(n)], [p.message(r) for _ in range(n)]
    out = [] if p.dir == "rx" else [" ".join(f"{w:x}" for w in s.lesson.send(m)) for m in (said if p.dir == "tx" else answers)]
    job = dict(driver=s.talk.as_json(p.count if p.dir != "tx" else 0), say=out, want=0 if p.dir == "tx" else n)
    q = subprocess.Popen(["node", os.path.join(HERE, "browser.js")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    first, taken, cuts, end, k = True, None, [], None, 0
    try:
        for line in q.stdout:
            x, reply = json.loads(line), []
            if x["what"] == "job":
                reply = job
            elif x["what"] == "write":
                if first:
                    d.b.device, first = sum(v << i for i, v in enumerate(p.rest)), False
                d.write_report(bytes(x["data"]), x["now"])
                taken = taken or d.taken
            elif x["what"] == "peek":
                reply = list(d.read(partner.request(0xA1, 1, 0x0300, 0, 8)))
            elif x["what"] == "ask":
                reply = [list(a) for a in d.until(d.b.ns + 2 * MS)]
            elif x["what"] == "loaded":
                taken, t = None, d.b.ns
                for m in said if p.dir == "rx" else []:
                    t = s.device(m, r, t + 5 * MS)
            elif x["what"] == "said":
                cuts.append(taken)
                taken, t = None, d.b.ns
                if p.dir == "both":
                    t = s.device(said[k], r, t + 0.1 * MS)
                d.until(t + 3 * MS + s.talk.lasts([0] * 4)) if p.dir == "tx" else None
                k += 1
            else:
                end = x
            q.stdin.write(json.dumps(reply) + "\n")
            q.stdin.flush()
            if end:
                break
    finally:
        q.stdin.close()
        q.wait(20)
    if not end:
        return p, "the browser gave up"
    got = [s.lesson.got([int(w, 16) for w in x.split()]) for x in end["heard"].splitlines()]
    if p.dir != "tx" and got != said:
        return p, f"{end['state']}: {len(got)} messages of {n}, or wrong ones"
    cuts.append(d.b.ns)
    for m, a, b in zip(said if p.dir == "tx" else answers if p.dir == "both" else [], cuts, cuts[1:]):
        before, waves = s.sent(a)
        waves = [[e for e in w if e[0] <= b] for w in waves]
        if p.lanes > 1:
            waves[0].insert(0, (0.0, before[0]))
            waves[2].insert(0, (0.0, before[2]))
        bad = p.judge(m, *waves)
        if bad:
            return p, bad
    return p, None


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        p, wrong = trial(seed, i)
        print(p.name, p.family, p.dir, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", wrong or "right", flush=True)
