"""python mend/race.py SEED N [search]: N made-up formats, 60 messages each with pulses at random, read by the chip with and without mending.
search: the checksum unit looks for the place (patch 33), and checksums go up to 32 bits."""

import random
import sys
from multiprocessing import Pool

from mend import CLOCK, Format, Listener, judge, pulses, wave


SEARCH = "search" in sys.argv


def one(name):
    rng = random.Random(name)
    width = rng.choice((14, 15, 16, 16, 21, 24, 24, 32, 32) if SEARCH else (8, 10, 12, 14, 15, 16, 16, 16))
    f = Format(rng.randrange(8, min(200, 240 - width)), width, rng.getrandbits(width) | 1, rng.getrandbits(width), rng.getrandbits(width), rng.random() < .4)
    bit, length = 8 * CLOCK * rng.choice((4, 8, 15, 24)), rng.choice((.1, .3, .6, 1.))
    frames = [f.frame([rng.getrandbits(1) for _ in range(f.n)]) for _ in range(60)]
    waves = [wave(f, x, bit, pulses(rng, f.bits, 1.2, length)) for x in frames]
    rest = max(4, 20000 // int(bit) if SEARCH else f.bits * 2800 // int(bit))
    return width, length, [judge(f, frames, Listener(f, bit, m, SEARCH).play(waves, rest)) for m in (False, True)]


if __name__ == "__main__":
    total = {}
    with Pool(4) as pool:
        for width, length, both in pool.imap_unordered(one, [f"{sys.argv[1]}{i}" for i in range(int(sys.argv[2]))]):
            for key in ((f"{width // 8 * 8}", length), (f"{width // 8 * 8}", "all")) if SEARCH else ((width >= 14, length), (width >= 14, "all")):
                row = total.setdefault(key, [0] * 5)
                for i, v in enumerate((60, both[0][0], both[0][1], both[1][0], both[1][1])):
                    row[i] += v
    print("checksum, pulse length in bits: messages, right before, wrong before, right now, wrong now")
    for (wide, length), row in sorted(total.items(), key=str):
        print({True: "14 to 16 bits", False: "8 to 12 bits", "8": "14 or 15 bits", "16": "16 or 21 bits"}.get(wide, f"{wide} bits"), length, *row)
