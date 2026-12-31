"""Every test on a chip that has had an earlier life, and that nobody has reset since.

  RECORD=lives.json PYTHONPATH=. python -m pytest -p washing.earlier DIRECTORY ...           keeps what the hosts of these tests say to their chips first
  EARLIER=lives.json|random [WASH=1] PYTHONPATH=. python -m pytest -p washing.earlier DIRECTORY ...

EARLIER=lives.json: the chip first runs another program from that file for a while, `random`: random programs with random settings on all engines. Then the host stops everything, with WASH=1
it washes the chip (wash.py), with WASH=pins|levels|flags|reflexes|settings|received|crc only that part, and the test's own host comes. Only benches that use lib/board.py."""

import json
import os
import random

from lib import board
from washing import wash

R, run = board.R, board.run
LIFE = 120000                                   # clocks of a test that are kept, and at most played again
lives, begun = {}, 0
plain = board.Board.__init__
transfer = board.Board.transfer


def start(self, *a, **k):
    global begun
    plain(self, *a, **k)
    if "RECORD" in os.environ:
        name = os.environ.get("PYTEST_CURRENT_TEST", "?").split("::")[0]
        self.said = None if lives.get(name) else lives.setdefault(name, [])
    if "EARLIER" in os.environ:
        begun += 1
        rng = random.Random(f"{os.environ.get('SEED', '')} {begun}")
        n, half, self.half = self.n, self.half, 5
        self.life = life(self, rng)
        run(self.host.write(R.glob(R.G_CTRL), [0x6F0]))
        what = os.environ.get("WASH", "0")
        if what == "1":
            run(wash.wash_all(self.host))
        elif what != "0":
            only(self, what)
        self.clock(20)
        self.n, self.half = n, half


def only(self, what):
    """One thing instead of the whole washing: who did it?"""
    if what == "pins":
        self.write(R.glob(R.G_PINSEL), [0] * 14)
    for e in range(4):
        if what == "levels":
            self.write(R.eng(e, R.E_PC), 15)
        if what == "flags":
            self.write(R.eng(e, R.E_FLAGS), 0x20F)
        if what == "reflexes":
            self.write(R.eng(e, R.E_REFLEX), [0] * 8)
        if what == "settings":
            self.write(R.eng(e, R.E_START), [0, 63, 1] + [0] * 7)
        for _ in range(4 * (what == "received")):
            self.read(R.eng(e, R.E_RXFIFO))
    if what == "crc":
        for c in (R.CRC0, R.CRC1):
            self.write(R.glob(c), [0] * 7)


def keep(self, data):
    said = self.__dict__.get("said")
    if said is not None and self.n < LIFE and data[0] == 2:
        said.append([self.n, list(data)])
    return transfer(self, data)


def life(self, rng):
    """What the chip does before the test. Returns its name"""
    name = os.environ["EARLIER"]
    if name == "random":
        w = lambda k: [rng.getrandbits(16) for _ in range(k)]
        self.write(R.SRAM_BASE, w(512))
        for e in range(4):
            self.write(R.BANK_BASE + R.STORE_WORDS * e, w(32))
            self.write(R.eng(e, 1), [rng.randrange(32), 31, rng.randrange(1, 9)] + w(8))
            self.write(R.eng(e, R.E_REFLEX), w(8))
            for x in w(5):
                self.write(R.eng(e, R.E_TXFIFO), x)
        self.write(R.glob(R.G_PINSEL), w(14))
        for c in (R.CRC0, R.CRC1):
            self.write(R.glob(c), w(7))
        for x in w(3):
            self.write(R.glob(R.MBOX), x)
        self.write(R.glob(R.G_CTRL), 0x50F)
        for _ in range(rng.randrange(2, 20)):
            self.ui = rng.getrandbits(5)
            self.clock(rng.randrange(200))
        self.ui = 0
        return name
    if not lives:
        lives.update(json.load(open(name)))
    here = os.environ.get("PYTEST_CURRENT_TEST", "?").split("/")[0]
    who = rng.choice(sorted(k for k in lives if k.split("/")[0] != here and lives[k]))
    begin, first = self.n, lives[who][0][0]
    for at, data in lives[who]:
        self.clock(min(2000, max(0, at - first - (self.n - begin))))
        transfer(self, data)
        if self.n - begin > LIFE:
            break
    self.clock(rng.randrange(3000))
    return who


def pytest_collection_modifyitems(items):
    if "RECORD" in os.environ:                                          # three tests a file are enough to hear its host
        n = {}
        items[:] = [i for i in items if n.setdefault(i.path, []).append(i) or len(n[i.path]) <= 3]


def pytest_configure(config):
    board.Board.__init__, board.Board.transfer = start, keep


def pytest_terminal_summary(terminalreporter):
    if "RECORD" in os.environ:
        old = json.load(open(os.environ["RECORD"])) if os.path.exists(os.environ["RECORD"]) else {}
        json.dump({**old, **{k: v for k, v in lives.items() if v}}, open(os.environ["RECORD"], "w"))
    if "EARLIER" in os.environ:
        terminalreporter.write_line(f"{begun} chips with an earlier life")
