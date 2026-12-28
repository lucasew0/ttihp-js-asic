"""pytest plugin: notes every combination of situations that a simulated bit-engine passes through.
SEEN=FILE python -m pytest -p unseen.watch_fuzz fuzz -k bit_engine, with VERIFY_SRC at a copy made by situations.watched"""

import os

from lib import sim

SEEN = set()
_clock = sim.Sim.clock


def clock(self):
    self.settle()
    if not self.rst:
        SEEN.add(self.a2 << 64 | self.a1 << 32 | self.a0)
    _clock(self)


def pytest_sessionstart():
    sim.Sim.clock = clock


def pytest_sessionfinish():
    with open(os.environ["SEEN"], "w") as f:
        f.writelines(f"{v:x}\n" for v in sorted(SEEN))
