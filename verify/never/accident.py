"""python never/accident.py [seed] [first word] [words]     one bit of the slave's program turns over, or an instruction is left out: does it then believe a stranger?

The stranger lets the master's message pass and turns one bit of its data word round on the way (`turn` in attacks.py: he has guessed the format). A slave
in order throws it away. Or he keeps the master's header and sends a word of his own with the same number as the tag (`same`: whoever leaves out the
calculation may compare the tag with that). Tried with every bit, one after the other; believed is what comes out of the mailbox."""

import collections
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import attacks  # noqa: E402,F401  (first: it sets the paths)
from link import Alone, R, fmt  # noqa: E402
from never import image  # noqa: E402

NOTHING, WORD = 0x8000, 0x5A5A


def begin(seed, **k):
    r = random.Random(seed)
    keys = [[r.getrandbits(16) for _ in range(4)] for _ in range(2)]
    x = Alone(keys, r.getrandbits(28) & ~1, **k)
    for _ in range(2):
        assert x.play(x.real(4))[0]
    x.places = {}
    x.code = image(*keys, True, 0, camp=True, places=x.places, **k)[0]
    return x, r


def turned(x, header, r):
    """The master's message with a word for the host, one bit of that word changed"""
    words, bit = x.key.seal(x.slot, header, WORD), r.randrange(16)
    words[1] ^= 1 << bit
    return fmt.draw(x.formats(x.slot)[0], words), WORD ^ 1 << bit


def same(x, header, r):
    """The master's header, then one number twice"""
    words, n = x.key.seal(x.slot, header, WORD), r.getrandbits(16)
    good = words[1] ^ WORD                                      # the mask of the word: what the host would get is n without it
    words[1:] = n, n
    return fmt.draw(x.formats(x.slot)[0], words), n ^ good


def accident(x, state, word, value, r):
    """What the host of the damaged slave gets: 'stranger' (his word), 'master' (it still understands the right one), 'deaf', 'rubbish'"""
    b, slot, n = x.b, x.slot, x.b.n
    b.sim.restore(state)
    b.write(R.SRAM_BASE + word, [value])
    x.heard, his = [], set()
    for way in turned, same:
        for header in (1, 3):                                   # one of the two is a new word
            wave, w = way(x, header, r)
            his.add(w)
            x.play(wave)
    got = set(x.heard)
    if got & his:
        out = "stranger"
    elif got:
        out = "rubbish"
    else:
        for header in (1, 3):
            x.play(x.real(header, WORD))
        out = "master" if WORD in x.heard else "rubbish" if x.heard else "deaf"
    x.slot, b.n = slot, n
    return out


def every(seed, words, **k):
    """{(word, bit, 16 for an instruction left out): what happened}"""
    x, r = begin(seed, **k)
    state, out = x.b.sim.snapshot(), {}
    for word in words:
        for bit in range(17):
            out[word, bit] = accident(x, state, word, x.code[word] ^ 1 << bit if bit < 16 else NOTHING, r)
    return out


def place(names, word):
    a, n = max((v, k) for k, v in names.items() if v <= word)
    return f"{n}+{word - a}"


def job(a):
    return every(a[0], a[1])


def main():
    seed, first, count = (int(a) for a in (sys.argv[1:] + ["0", "0", "512"][len(sys.argv) - 1:]))
    names, found = {}, {}
    image([0] * 4, [0] * 4, True, 0, places=names)
    with multiprocessing.Pool(4) as p:
        for out in p.imap(job, [(seed, range(a, min(a + 8, first + count))) for a in range(first, first + count, 8)]):
            found |= out
            for (w, b), what in out.items():
                if what in ("stranger", "rubbish"):
                    print(what, place(names, w), f"bit {b}" if b < 16 else "left out", flush=True)
    print(len(found), dict(collections.Counter(found.values())))


if __name__ == "__main__":
    main()
