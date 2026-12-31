"""Any tests of ours, with the chip loaded from a flash instead of over the host's SPI port:

  PYTHONPATH=. python -m pytest -p alone.along crowd typist

What a bench writes first over the host's port is not sent. It becomes an image in a flash (image.py), and the chip starts from it, by its two
pins after a reset. Meanwhile the bench stands still, because the flash's pins are the ones its device may hang on.
Everything the bench does afterwards goes the usual way."""

import atexit
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, "..")) if p not in sys.path]

import conftest  # noqa: E402,F401  (makes the changed chip)
from image import STEP, build  # noqa: E402
from lib import board as lib_board  # noqa: E402

from flash import DO, Flash  # noqa: E402

Board, CSN, SCK = lib_board.Board, lib_board.CSN, lib_board.SCK
count = Counter()
transfer, clock, init = Board.transfer, Board.clock, Board.__init__


def boot(b):
    """The chip `b.sim`, reset, reads its image"""
    todo, b.todo = b.todo, None
    if not todo:
        return
    s, image, at = b._sim, build(todo), (b.ui & 31) * STEP        # what the inputs say is also the number of the image
    flash = Flash(lambda a: image[a - at] if 0 <= a - at < len(image) else 0)
    before, seen = s.uio_in, 1
    s.rst_n, s.ui_in = 0, SCK | b.ui
    for k in range(4_000_000):
        if k == 10:
            s.rst_n = 1
        s.uio_in = before & ~DO | DO * seen
        s.clock()
        if s.uio_oe == 0xEB or not flash.reads:
            seen = flash.clock(s.uio_out, s.uio_oe)
        if flash.reads and s.uio_oe != 0xEB:                    # let go: the pins are the program's
            break
    else:
        raise AssertionError("the chip read no image")
    assert not flash.wrong, flash.wrong[:3]
    s.uio_in = before
    s.ui_in = CSN | b.ui                                        # from now on there is a computer again, and its CS_n has been high
    for _ in range(4):
        s.clock()
    count["chips started from a flash"] += 1
    count["clocks for it"] += k
    count["most clocks"] = max(count["most clocks"], k)


def start(self, *a, **k):
    self.todo = None
    init(self, *a, **k)
    self.todo = [] if "uio_oe" in self._sim._get else None      # not where the bench has put a device in front of the chip


def sent(self, data):
    if self.todo is not None and data[0] == 2 and len(data) > 4:
        self.todo.append(("w", data[1] << 8 | data[2], [data[i] << 8 | data[i + 1] for i in range(3, len(data) - 1, 2)]))
        return [0] * len(data)
    if self.todo is not None:
        boot(self)
    return transfer(self, data)


def look(self):
    if getattr(self, "todo", None):
        boot(self)                                              # whoever touches the chip finds it loaded
    return self._sim


def clocked(self, n=1):
    if getattr(self, "todo", None) is not None:
        boot(self)
    return clock(self, n)


Board.__init__, Board.transfer, Board.clock = start, sent, clocked
Board.sim = property(look, lambda self, s: self.__dict__.update(_sim=s))


@atexit.register
def told():
    if count:
        print("\n" + ", ".join(f"{k}: {v}" for k, v in count.items()))
