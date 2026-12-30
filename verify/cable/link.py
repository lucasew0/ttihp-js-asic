"""Two chips on a cable of `cable.v`"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from cable import R, SLOWEST, image  # noqa: E402
from design import CHIP  # noqa: E402
from lib.board import CSN, MOSI, SCK, Host, run  # noqa: E402
from lib.sim import Sim  # noqa: E402

FILES = CHIP + [os.path.join(HERE, "cable.v")]
OPEN = 4


class End:
    """The host's side of one of the chips"""
    half = 5

    def __init__(self, link, name):
        self.link, self.ui, self.uo, self.ui_level = link, "ui_" + name, "uo_" + name, 0
        self.host = Host(self)

    def level(self, v):
        setattr(self.link.sim, self.ui, v)

    def clock(self, n):
        self.link.clocks(n)

    def transfer(self, data):
        out = []
        self.level(0)
        self.clock(self.half)
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                bit = MOSI if byte >> i & 1 else 0
                self.level(bit)
                self.clock(self.half)
                v = v << 1 | getattr(self.link.sim, self.uo) >> 7
                self.level(bit | SCK)
                self.clock(self.half)
            out.append(v)
        self.level(0)
        self.clock(self.half)
        self.level(CSN)
        self.clock(self.half)
        return out

    def write(self, addr, words):
        run(self.host.write(addr, words))

    def read(self, addr, n=1):
        return run(self.host.read(addr, n))

    def load(self, role, **k):
        ram, bits, self.names, _ = image(role, **k)
        self.write(R.SRAM_BASE, ram)
        shift = R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False, autopull=True, autopush=True)
        for e in range(4):
            self.write(0x4000 + 0x20 * e, bits)
            self.write(R.eng(e, R.E_DIV_INT), [SLOWEST, 0, shift])
            self.write(R.eng(e, R.E_LANEIN0), [R.lane_in(R.uio(e))])
            self.write(R.eng(e, R.E_PC), [15])
            self.write(R.eng(e, R.E_START), [0])
            self.write(R.glob(R.G_PINSEL) + e, [R.pinsel(e, 0)])
        self.write(0x8090, [15, 0x1021, 0, 0xFFFF, 0])
        self.write(R.glob(R.G_CTRL), (0x10F if os.environ.get("CABLE_SLOW") else 0x90F))         # with fetch ahead

    def var(self, name, n=1, at=0):
        return self.read(R.SRAM_BASE + self.names[name] + at, n)

    def wires(self):
        return [self.var("WIRES", 8, 8 * e) for e in range(4)]

    def speeds(self):
        return [self.read(R.eng(e, R.E_DIV_INT)) for e in range(4)]

    def say(self, a, b):
        """True if there was room"""
        if self.read(R.glob(R.MBOX_STAT)) & 7 > 2:
            return False
        self.write(R.glob(R.MBOX), a)
        self.write(R.glob(R.MBOX), b)
        return True

    def heard(self):
        out = []
        while len(out) < 64 and self.read(R.glob(R.MBOX_STAT)) & 0x80:
            out.append(self.read(R.glob(R.MBOX)))
        return out


class Link:
    def __init__(self, net_a=(0, 1, 2, 3), net_b=(0, 1, 2, 3), rate=(255,) * 4, ppm=0, **k):
        self.sim, self.n, self.ppm, self.debt = self.make(), 0, ppm, 0
        s = self.sim
        s.ui_a = s.ui_b = CSN
        s.rate, s.stuck, s.noise, s.spike, s.hold_b = 0, 0, 0, 0, 0
        self.plug(net_a, net_b)
        self.rates(rate)
        s.rst_n = 0
        s.clocks(10)
        s.rst_n = 1
        s.clocks(5)
        self.a, self.b = End(self, "a"), End(self, "b")
        self.b.load(1, **k)
        self.a.load(0, **k)
        self.start = self.n

    def make(self):
        return Sim(FILES, "cable_top")

    def tick(self, n):
        self.sim.clocks(n)

    def plug(self, net_a, net_b):
        self.sim.net_a, self.sim.net_b = (sum(v << 3 * i for i, v in enumerate(n)) for n in (net_a, net_b))

    def rates(self, rate):
        self.sim.rate = sum(v << 8 * i for i, v in enumerate(rate))

    def clocks(self, n):
        """The other end's crystal is slower by `ppm`: it misses a clock now and then"""
        while n:
            k = n
            if self.ppm:
                k = min(n, max(1, int((1e6 - self.debt) / self.ppm)))
            self.tick(k)
            self.n += k
            n -= k
            self.debt += k * self.ppm
            if self.debt >= 1e6:
                self.debt -= 1e6
                self.sim.hold_b = 1
                self.tick(1)
                self.sim.hold_b = 0
                self.n += 1


class Talk:
    """Both hosts have messages for each other and note what comes out"""
    def __init__(self, link, seed):
        self.link, r = link, random.Random(seed)
        self.sent, self.got = {"a": [], "b": []}, {"a": [], "b": []}
        self.rng = {"a": random.Random(r.random()), "b": random.Random(r.random())}

    def step(self, talk=True, only="ab"):
        for n in only:
            end = getattr(self.link, n)
            if talk:
                m = self.rng[n].getrandbits(32)
                if end.say(m >> 16, m & 0xFFFF):
                    self.sent[n] += [m >> 16, m & 0xFFFF]
                else:                                           # the same again next time
                    r = self.rng[n]
                    self.rng[n] = random.Random(r.random())
            self.got[n] += end.heard()

    def go(self, clocks, talk=True):
        end = self.link.n + clocks
        while self.link.n < end:
            self.step(talk)

    def right(self):
        """Nothing wrong, doubled or out of order so far; and how many words have arrived"""
        pairs = (self.sent["a"], self.got["b"]), (self.sent["b"], self.got["a"])
        return all(s[:len(g)] == g for s, g in pairs), [len(g) for _, g in pairs]

    def finish(self, clocks=2_000_000):
        end = self.link.n + clocks
        while self.link.n < end and [len(v) for v in self.sent.values()] != [len(self.got["b"]), len(self.got["a"])]:
            self.step(False)
            self.link.clocks(200)
        return self.sent["a"] == self.got["b"] and self.sent["b"] == self.got["a"]
