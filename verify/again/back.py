"""python again/back.py moment|never NUMBER [NUMBER ...]        two chips that work together; one loses its power, comes back and is loaded again by its host

  moment   "the same moment" (verify/moment): either end. Do the two beat together again, and do they count the same beat?
  never    "never twice" (verify/never): either end. Both hosts go on talking. Of what each one says at most one word may be missing, the first after
           the start or the one that was on its way; everything after it must arrive, once and in order
  ANY CABLE has this test in its own study: python cable/study.py --what back"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def moment(seed, who):
    """(largest distance between the beats in ns, do the two count the same)"""
    sys.path[:0] = [os.path.join(HERE, "../moment")]
    import moment as M
    r = random.Random(f"again/{seed}/{who}")
    p = M.Pair(**M.draw(seed))
    p.go(14e6)
    p.ends[who].write(M.R.glob(M.R.G_CTRL), 0x2F0)              # nothing comes from it any more
    p.go(r.uniform(1e5, 3e6))
    new = M.End(bool(who), "both", M.CHECK)                     # and this is a chip after its reset
    new.clock(r.randrange(20000))
    new.begin()
    p.ends = [new if i == who else e for i, e in enumerate(p.ends)]
    new.pair, p.on_way, p.uo[who] = p, [[], []], new.sim.uo_out & 14
    p.ends[1 - who].sim.uio_in = 0xF7
    p.go(16e6)
    t = p.t[0]
    p.go(4e6)
    for _ in range(3):                                          # a beat may fall between the two
        n = [e.var("N") for e in p.ends]
        if n[0] == n[1]:
            break
    return max(map(abs, p.apart(t))), n[0] == n[1]


def never(seed, who, words=10):
    """(did it work, slots until it did, words that are missing in each direction: [of the one that came back, of the other one])"""
    sys.path[:0] = [os.path.join(HERE, "../never")]
    import link as L
    import study as S
    r = random.Random(f"again/{seed}/{who}")
    t = S.Talk(seed, 400)
    for _ in range(r.randrange(16, 24)):
        t.slot()
    ok, l, other = t.so_far(), t.link, 1 - who
    old = (l.a, l.b)[who]
    old.write(0x8080, 0x2F0)
    for e in range(4):
        old.write(0x8000 + 0x20 * e + 7, [0])                   # nothing comes from it any more
    done = len(t.got[who])                                      # what its host has got of the other one's words
    off = r.choice((1, 5, 30, 90)) + r.random()
    for _ in range(int(off)):
        l.run(L.SLOT)
        if t.given[other] < 400 and (l.a, l.b)[other].say(t.lists[other][t.given[other]]):
            t.given[other] += 1
        t.got[other] += (l.a, l.b)[other].heard()
    l.run(int(off % 1 * L.SLOT))
    new = L.End(L.CHIP, L.TOP, uio_in=0xFF, ena=1)
    slot = (t.first + round((l.n - l.begin) / L.SLOT) + 2) & ~1  # its host has a clock: the number of the slot never goes back
    new.load(*t.keys, bool(who), slot, camp=bool(who))
    new.link = l
    if who:
        l.b = new
    else:
        l.a = new
    new.go()
    before = len(t.got[other])
    t.got[who], t.lists[who], t.given[who] = [], [r.getrandbits(16) for _ in range(words)], 0
    t.got[other] = []
    end = t.given[other]
    missing = None
    for n in range(300):
        t.slot()
        came = t.got[who]
        if t.got[other][-1:] == t.lists[who][-1:] and len(came) >= words:
            back = t.got[other]
            k = next((i for i in range(done - 1, end + 8) if t.lists[other][i:i + len(came)] == came), None)
            first = next((i for i in (0, 1) if back[-words + i:] == t.lists[who][i:]), None)
            if k is None or first is None:
                return False, n, (first, k), before
            missing = first, max(0, k - done)
            break
    return ok and missing is not None and max(missing) <= 1, n, missing


if __name__ == "__main__":
    for s in sys.argv[2:]:
        for who in (0, 1):
            print(sys.argv[1], s, "ab"[who], globals()[sys.argv[1]](int(s), who), flush=True)
