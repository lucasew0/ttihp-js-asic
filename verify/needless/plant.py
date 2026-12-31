"""python needless/plant.py SEED 300 PROGRAM.json ...: one mistake at a time in finished programs. How many does `flow.py` notice, by more finds of a kind than the right program has?"""

import json
import os
import random
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

from flow import Flow, reads_writes, tables  # noqa: E402

KINDS = ("left out", "wrong register", "wrong number", "wrong condition", "one place off", "swapped")


def mistake(r, words, code):
    """-> (kind, place in `words`, the changed words), at one of the places `code`"""
    while True:
        kind, i = r.choice(KINDS), r.choice(code)
        w, op = words[i], words[i] >> 12
        new, used = list(words), sorted({x for a in code for x in set().union(*reads_writes(words[a])) if x < 8}) or [1]
        if kind == "left out":
            new[i] = 0xF000
        elif kind == "wrong register":
            fields = {0: (9, 6), 1: (9, 6), 4: (9, 6), 5: (9, 6), 10: (6,)}.get(op, () if op in (8, 11, 15) else (9,))
            if not fields:
                continue
            f = r.choice(fields)
            new[i] = w & ~(7 << f) | r.choice(used) << f
        elif kind == "wrong number" and op in (1, 2, 3, 4, 5, 6, 7, 12, 13, 14):
            m = 63 if op in (1, 4, 5) else 15 if op == 14 else 255
            new[i] = w & ~m | (w & m) + r.choice((-1, 1)) & m
        elif kind == "wrong condition" and op == 8 and w >> 8 & 15:
            new[i] = w ^ 0x300 if w >> 8 & 15 in (1, 2) else w ^ 0x700 if w >> 8 & 15 in (3, 4) else w ^ 0x300
        elif kind == "one place off" and op == 8:
            new[i] = w & 0xFF00 | (w & 255) + r.choice((-1, 1)) & 255
        elif kind == "swapped" and i + 1 in code:
            new[i], new[i + 1] = words[i + 1], words[i]
        if new != words:
            return kind, i, new


def signs(words, origin, about):
    """How many finds of each kind, and the analysis. `about`: names and tables, from flow.tables"""
    f = Flow(words, origin, *about)
    return Counter(what for _, what in f.finds()), f


if __name__ == "__main__":
    seed, n = sys.argv[1], int(sys.argv[2])
    total = {k: [0, 0] for k in KINDS}
    for path in sys.argv[3:]:
        j = json.load(open(path))
        words, o = j["words"], j["origin"]
        about = tables(j["text"], o)
        r = random.Random(f"{seed}/{path.split('/')[-1]}")
        right, f = signs(words, o, about)
        code, hit = sorted(a - o for a in f.before), 0
        for _ in range(n):
            kind, i, new = mistake(r, words, code)
            got = signs(new, o, about)[0] - right
            total[kind][0] += bool(got)
            total[kind][1] += 1
            hit += bool(got)
        print(path.split("/")[-2:], len(words), "words,", sum(right.values()), "finds,", hit, "of", n, flush=True)
    print({k: f"{a} of {b}" for k, (a, b) in total.items()})
