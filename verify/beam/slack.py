"""Is the picture ever late? The longest time between two visits to the picture's queue, worked out from the machine code.

As in soon/: the clocks of each instruction from `lib/cost.py`, and every branch may go both ways, but a loop only as often as it can. Just before `feed` returns
the queue was full: four words, each good for 16 points of 22 clocks. The first of them may be taken at once, so a fifth one is wanted 4 x 352 clocks later at
the earliest."""

import os
import sys
from functools import lru_cache

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

from beam import WIDE, image  # noqa: E402
from lib.cost import beside_host, clocks  # noqa: E402

LOOPS = dict(bar=4, clear=4, word=4, flush=6)           # how often each is passed at most; (flush: four words fit into the queue, and one may be on its way)
WANTED = 4 * 16 * WIDE


def longest(code, names, loops=LOOPS):
    """-> (clocks from the look that finds the queue full until the next word is in it, the place from which that way goes on)"""
    feed, pulse, heads = names["feed"], names["pulse"], {names[n]: k for n, k in loops.items()}
    cost = [clocks(w) for w in code]
    out = next(a for a in range(feed, pulse) if code[a] >> 12 == 7)
    back = [a + 1 for a, w in enumerate(code) if w >> 12 == 9 and w & 511 == feed]

    @lru_cache(None)
    def way(pc, passed, inside):
        """The longest way from here until the next visit has put its first word into the queue. `inside`: still in this visit, going to its return"""
        if pc == feed:
            return sum(cost[feed:out + 1])
        if pc in heads:
            seen = dict(passed)
            seen[pc] = seen.get(pc, 0) + 1
            if seen[pc] > heads[pc]:
                return -10 ** 9
            passed = tuple(sorted(seen.items()))
        w, op = code[pc], code[pc] >> 12
        if op == 8:
            to = (pc + 1 + (w & 255) - (w & 128) * 2) & 511
            ways = [to] if w >> 8 & 15 == 0 else [to, pc + 1]
        elif op == 9:
            ways = [w & 511]
        elif op == 10:                                                  # to any place from which `feed` is called
            assert inside
            return cost[pc] + max(way(a, (), False) for a in back)
        else:
            ways = [pc + 1]
        return cost[pc] + max(way(a, passed, inside) for a in ways)

    begin = max(back, key=lambda a: way(a, (), False))
    return beside_host(clocks(0x6000) + 2 * clocks(0) + way(pulse, (), True)), max((a, n) for n, a in names.items() if a <= begin)[1]


if __name__ == "__main__":
    code, names = image()
    print("%d clocks, from %s" % longest(code, names), "- wanted after", WANTED)
