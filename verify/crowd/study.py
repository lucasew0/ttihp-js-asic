"""python crowd/study.py                 random buses with 1 to 112 devices, 400 kHz and 1 MHz; the host changes registers meanwhile
python crowd/study.py --speed         how fast can the bus be, with the device loaded early and without?
python crowd/study.py --mistakes      every instruction of the three programs left out once: does the bus notice?"""

import argparse
import os
import random
import sys
from collections import Counter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from crowd.bus import Device, FAST, Late, Master, draw, memory, scaled, talk  # noqa: E402
from crowd.crowd import CODE, DEVICES, EARS, R, VOICE, crowd, firmware, start  # noqa: E402

NOP = 0xF000                            # byte-engine
BIT_NOP = 6 << 13 | 7 << 4              # bit-engine


def run(seed, times, early=True, how_many=None, transactions=40, spoil=None, hasty=True):
    """What was wrong on one random bus, or None"""
    rng = random.Random(f"crowd{seed}")
    devices = draw(rng, how_many or rng.choice((1, 5, 20, 60, 112)))
    b = crowd(devices, early, running=False)
    if spoil:
        b.write(*spoil)
    model = {a: Device(r) for a, r in devices.items()}
    places = {a: b.read(R.SRAM_BASE + DEVICES + a) & 0x1FF for a in devices}
    m = Master(b, times, rng)
    m.begin()                           # the chip joins while others talk
    for _ in range(rng.randrange(1, 9)):
        m.bit(rng.getrandbits(1))
    start(b)
    m.now = b.ns
    try:
        for _ in range(rng.randrange(1, 30)):
            m.bit(rng.getrandbits(1))
        m.end()
        wrong = talk(m, model, rng, transactions, places, hasty)
        m.begin()                           # a read that ends in its last acknowledge is only written down at the next START
        m.end()
        return wrong or memory(b, devices, model)
    except (Late, AssertionError) as e:
        return str(e)


def many(job):
    seed, fast = job
    return run(seed, scaled(1) if fast else FAST, transactions=100)


def speed(job):
    seed, khz, early = job
    return run(seed, scaled(1000 / khz), early)


def places_to_spoil():
    from braavos.bitasm import assemble
    from crowd.crowd import ANSWER, DIRECTION, LISTEN
    out = [(R.SRAM_BASE + CODE + i, NOP) for i in range(len(firmware()[0]))]
    for e, text in ((EARS, LISTEN.format(last=6, direction=DIRECTION)), (VOICE, ANSWER)):
        out += [(R.BANK_BASE + e * R.STORE_WORDS + i, BIT_NOP) for i in range(len(assemble(text).words))]
    return out


def mistake(spoil):
    for seed in range(4):
        why = run(9000 + seed, FAST if seed % 2 else scaled(1), spoil=spoil)
        if why:
            return spoil, why
    return spoil, None


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--speed", action="store_true")
    p.add_argument("--mistakes", action="store_true")
    p.add_argument("--first", type=int, default=1000)
    p.add_argument("--count", type=int, default=200)
    a = p.parse_args()
    with Pool() as pool:
        if a.speed:
            for early in (True, False):
                for khz in range(400, 1501, 100):
                    r = pool.map(speed, [(a.first + s, khz, early) for s in range(20)])
                    print("early" if early else "late ", khz, "kHz:", sum(x is None for x in r), "of 20", *[x for x in r if x][:1])
        elif a.mistakes:
            r = pool.map(mistake, places_to_spoil())
            print(sum(w is not None for _, w in r), "of", len(r), "noticed; not:", [hex(s[0]) for s, w in r if w is None])
        else:
            for fast in (False, True):
                r = pool.map(many, [(a.first + s, fast) for s in range(a.count)])
                print("1 MHz:  " if fast else "400 kHz:", Counter(x or "right" for x in r))
