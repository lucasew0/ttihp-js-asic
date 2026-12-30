"""Anything at all happens to the field: cut and broken commands, answers talked over, noise, the field flickers and goes. Then a phone asks as it should
and must be told the device's last message.

  python3 rubbish.py SEED 0 40"""

import sys
from collections import Counter

import phone
from phone import Table
from reader import Wrong, crc, frame, pauses


def rubbish(r, rnd, us):
    """Fills so many us with things that no good reader does. -> what"""
    did, t, end = Counter(), r.b.ns, r.b.ns + us * 1000
    off = []
    while t < end:
        kind = rnd.choice(("noise", "random", "cut", "parity", "long", "early", "gone", "flicker"))
        did[kind] += 1
        good = rnd.choice(([0x93, 0x20], [0x95, 0x20], [0x30, rnd.randrange(16)], [0x50, 0], [rnd.randrange(256) for _ in range(rnd.randint(1, 14))]))
        good = bytes(good) + (crc(good) if rnd.random() < .7 and len(good) != 2 or good[0] in (0x30, 0x50) else b"")
        if kind == "noise":                              # pauses of any length anywhere
            for _ in range(rnd.randint(1, 60)):
                t += rnd.expovariate(1 / 12000)
                w = rnd.choice((rnd.uniform(20, 1000), rnd.uniform(1000, 30000)))
                off.append((t, t + w))
                t += w
        elif kind == "gone":
            w = rnd.uniform(1e4, 3e6)
            off.append((t, t + w))
            t += w + rnd.uniform(0, 3e5)
        elif kind == "flicker":                          # a field that is just strong enough
            for _ in range(rnd.randint(1, 40)):
                w = rnd.uniform(500, 40000)
                off.append((t, t + w))
                t += w + rnd.uniform(500, 60000)
        else:
            if kind == "random":
                bits = [0] + [rnd.getrandbits(1) for _ in range(rnd.randint(0, 120))] + [0]
            elif rnd.random() < .3:
                bits = frame([rnd.choice((0x26, 0x52))], short=True)
            else:
                bits = frame(good)
            if kind == "cut":
                bits = bits[:rnd.randint(1, len(bits))]
            if kind == "parity":
                k = rnd.randrange(len(bits))
                bits[k] ^= 1
            if kind == "long":
                bits = bits[:-1] * rnd.randint(2, 4) + [0]
            for p in pauses(bits):
                off.append((t + p * r.bit, t + p * r.bit + r.width))
            t += len(bits) * r.bit
            t += rnd.uniform(0, 1.5e5) if kind == "early" else rnd.uniform(5e4, 3e6)         # it talks on before or into the answer
    r.off += sorted(off)
    r.run(t)
    r.off = []
    return did


def run(seed, i, us=12000, off=None, **k):
    t = Table(seed, i, **k)
    r, rnd = t.phone, t.rnd
    said, need = t.say(2)
    did = rubbish(r, rnd, max(us, need))
    if rnd.random() < .5 if off is None else off:
        r.off = [(t.tag.ns, t.tag.ns + 6e6)]             # the usual way: a phone comes, its field was off before
        r.rest(6000)
    r.rest(12000)
    try:
        r.find()
        got = t.shown()
    except Wrong as e:
        got = str(e)
    return got == said[-1], got, did


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    good, refused, did = 0, 0, Counter()
    for i in range(a, b):
        if phone.sure(seed, i) is False:
            refused += 1
            continue
        ok, got, d = run(seed, i)
        good, did = good + ok, did + d
        if not ok:
            print(i, phone.talker(seed, i)[0].family, got, dict(d), flush=True)
    print(good, "of", b - a - refused, "and", refused, "refused beforehand;", dict(did))
