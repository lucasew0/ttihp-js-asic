"""Leave out each instruction in turn: does the proof notice?

    python harmless/study.py lesson|crowd|phone|song|cable|never [--jobs 4]

Leaving one out need not do any harm: most of them make a message right or wrong, which is the business of other tests. This one only asks
whether the program can be led out of its own places."""

import argparse
import importlib
import multiprocessing
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from walk import Broken  # noqa: E402

NOP = 0xF000


def without(job):
    name, place = job
    rules = importlib.import_module(name + "_rules")
    w = rules.walk()
    code = list(w.code)
    if code[place] == NOP or place in w.rules.data:
        return place, "nothing to leave out", ""
    code[place] = NOP
    try:
        changed = rules.walk(code=code)
        changed.all()
    except Broken as e:
        return place, "noticed", str(e)
    return place, "no harm", w.place(place)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("program", choices=["lesson", "crowd", "phone", "song", "cable", "never"])
    a.add_argument("--jobs", type=int, default=4)
    o = a.parse_args()
    n = len(importlib.import_module(o.program + "_rules").walk().code)
    with multiprocessing.Pool(o.jobs) as pool:
        found = pool.map(without, [(o.program, i) for i in range(n)], chunksize=1)
    print(dict(Counter(what for _, what, _ in found)))
    print(Counter(why.split(" at ")[0] for _, what, why in found if what == "noticed").most_common())
    print("no harm:", " ".join(why for _, what, why in found if what == "no harm"))


if __name__ == "__main__":
    main()
