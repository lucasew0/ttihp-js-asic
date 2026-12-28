"""python never/attacks.py [--count N] [--jobs J]     somebody on the wires who knows everything about it except the key

  replay     plays a message again that the master sent 2, 4, ... 64 slots ago
  guess      picks a format of his own and sends three words in it. Do they arrive at all? And are they believed?
  informed   sends his three words in two formats at once, the two that the most listeners would accept (a clocked line may be slower than the
             listener thinks, and a pulse a little longer)
  turn       lets the real message pass and turns one bit of it round on its way, for which he has to know its format after its first bits
  listen     works out format and words of both messages from a recording, by trying every format of the description. Nothing stops him; the words
             are encrypted, and which of the two is the real message he can only guess

Controls: `fixed`, the same chip and the same cipher with one format for ever; `believe`, a slave that does not look at the tag."""

import argparse
import collections
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from link import Alone, fmt  # noqa: E402

FIXED = 0x4AA5 & ~2, 0x2001             # serial on one wire


def start(seed, **k):
    r = random.Random(seed)
    keys = [[r.getrandbits(16) for _ in range(4)] for _ in range(2)]
    x = Alone(keys, r.getrandbits(28) & ~1, **k)
    x.play(x.real(4))
    good, _ = x.play(x.real(4))
    assert good
    return r, x


def anything(r):
    return fmt.describe(r.getrandbits(16), r.getrandbits(16))[0]


BEST = fmt.Format((0, 1), "clocked", 9, (0, 0), 0), fmt.Format((2,), "width", 5, (0,), 0)


def attack(job):
    """[(did the words arrive as they were sent, were they believed)]"""
    kind, seed, n, control = job
    fixed = FIXED if "fixed" in control else None
    r, x = start(seed, fixed=fixed, believe="believe" in control)
    out, old = [], []
    for i in range(n):
        if i % 8 == 7:                                          # a good one now and then, or the slave goes to wait elsewhere
            good, _ = x.play(x.real(4))
            assert good, (job, i)
        slot = x.slot
        if kind == "replay":
            while len(old) < 32:
                old.append((x.slot, x.real(4)))
                assert x.play(old[-1][1])[0]
            slot = x.slot
            back = r.randrange(1, 33)
            wave = old[-back][1]
            words = x.key.seal(old[-back][0], 4, 0)
            old = old[1:] + [(slot, x.real(4))]
        elif kind == "turn":
            f, words = x.formats(slot)[0], x.key.seal(slot, 4, 0)
            words[r.randrange(3)] ^= 1 << r.randrange(16)
            wave = fmt.draw(f, words)
        else:
            words = [r.getrandbits(16) for _ in range(3)]
            wave = sum((fmt.draw(f, words) for f in ([x.formats(0)[0]] if fixed else BEST if kind == "informed" else [anything(r)])), [])
        good, heard = x.play(wave, look=True)
        out.append((heard == words, good))
    return kind, control, out


def every_format():
    seen = {}
    for x in range(0, 1 << 16):
        if x >> 5 & 0xFF in (0, 100, 200):
            one, two = fmt.describe(x & ~2, x)
            seen[one] = seen[two] = 1
    pairs = [f._replace(wires=w) for f in seen if len(f.wires) == 2 for w in ((0, 1), (1, 0), (0, 2), (2, 0), (1, 2), (2, 1))]
    return [f for f in seen if len(f.wires) == 1] + sorted(set(pairs))


def listen(job):
    """(slots, those in which he has read both messages, formats that fit, added up)"""
    seed, n = job
    r = random.Random(seed)
    key = fmt.Key(*[[r.getrandbits(16) for _ in range(4)] for _ in range(2)])
    formats = [f for f in every_format() if not f.lsb]          # either order of the bits will do, he cannot tell
    read = fit = 0
    for slot in range(n):
        real, other = key.formats(slot)
        words = key.seal(slot, 4, r.getrandbits(16))
        wave = sorted(fmt.draw(real, words) + fmt.draw(other, [r.getrandbits(16) for _ in range(3)]), key=lambda e: e[0])
        found = [f for f in formats if not isinstance(fmt.judge(f, wave, 0, 0.5), str)]
        read += {real._replace(lsb=0), other._replace(lsb=0)} <= set(found)
        fit += len(found)
    return n, read, fit


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=400)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    each = 100
    jobs = [(kind, a.seed + 1000 * k + i, each, control) for k, (kind, control) in enumerate((
        ("replay", ""), ("replay", "fixed"), ("replay", "fixed believe"), ("guess", ""), ("guess", "believe"), ("informed", ""), ("guess", "fixed"), ("guess", "fixed believe"),
        ("turn", ""), ("turn", "believe"))) for i in range(a.count // each)]
    total = collections.defaultdict(list)
    with multiprocessing.Pool(a.jobs) as p:
        for kind, control, out in p.imap_unordered(attack, jobs):
            total[kind, control] += out
        heard = p.map(listen, [(a.seed + 9000 + i, 25) for i in range(a.count // each)])
    for kind, control in dict.fromkeys((j[0], j[3]) for j in jobs):
        out = total[kind, control]
        print(f"{kind:9s} {control or 'as it is':14s} of {len(out)}: arrived {sum(x for x, _ in out)}, believed {sum(y for _, y in out)}")
    n, read, fit = map(sum, zip(*heard))
    print(f"listen    as it is       of {n}: both messages read {read}, formats that fit {fit / n:.1f} of {len(every_format()) // 2}")


if __name__ == "__main__":
    main()
