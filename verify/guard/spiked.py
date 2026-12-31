"""python guard/spiked.py: idea 59 found a clock spike with which a message wrote over the program that plays a whole I2C bus (48), and repaired the program. Here the program before
the repair, with the fence and without: does the fence save a program whose mistake nobody knows yet?"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../harmless")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import crowd_rules  # noqa: E402
import spike  # noqa: E402
from crowd import crowd as C  # noqa: E402
from guard import BANK, DOG, FENCE, REFUSED  # noqa: E402
from lib.board import R  # noqa: E402

whole = C.crowd


def fenced(setting):
    """Every bus that is made from here on has a fence below its tables"""
    def make(*a, **k):
        b = whole(*a, **k)
        b.write(R.glob(FENCE), setting)
        make.last = b
        return b
    C.crowd = make if setting else whole
    return make


def attacks(setting, addresses):
    make, out = fenced(setting), []
    for a in addresses:
        acks, changed, well = spike.attack(a, crowd_rules.before())
        out.append((changed, well, bool(setting) and bool(make.last.read(R.glob(FENCE)) & REFUSED)))
    C.crowd = whole
    return out


if __name__ == "__main__":
    addresses = [a for a in range(128) if a not in spike.DEVICES]
    for name, setting in (("without a fence", 0), ("with it", C.DEVICES | BANK), ("with it, and the watchdog", C.DEVICES | BANK | DOG)):
        x = attacks(setting, addresses)
        print(f"{name}: {len(x)} messages, program overwritten {sum(c > 0 for c, _, _ in x)}, no device answers any more {sum(not w for _, w, _ in x)}, refused {sum(r for *_, r in x)}", flush=True)
