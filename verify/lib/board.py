"""A chip in a Verilated bench, driven like cocotb's Host drives it but without a simulator loop.

`Board` clocks the bench, loads the chip over its host SPI port and records wires. `Host` offers the
interface of test/braavos_host.py, so firmware set-up code written for the cocotb tests runs here
as it is: `run(setup_rx(board.host))`."""

import os
import sys

from lib.sim import Sim

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if "VERIFY_SRC" in os.environ:          # another version of the chip comes with its own firmware
    ROOT = os.path.dirname(os.path.abspath(os.environ["VERIFY_SRC"]))
sys.path[:0] = [p for p in (os.path.join(ROOT, "sw"), os.path.join(ROOT, "test")) if p not in sys.path]

from braavos_host import Host as CocotbHost, R  # noqa: E402,F401

CLOCK_NS = 1e3 / 60
CSN, SCK, MOSI = 1 << 6, 1 << 7, 1 << 5


def run(coroutine):
    """Finish a coroutine that never really waits."""
    try:
        coroutine.send(None)
    except StopIteration as e:
        return e.value
    raise RuntimeError("the coroutine waits for a simulator")


class Host(CocotbHost):
    def __init__(self, board):
        self.board = board

    async def xfer(self, data):
        return self.board.transfer(data)

    def set_input(self, pin, level):
        self.board.ui = self.board.ui & ~(1 << pin) | level << pin

    def set_inputs(self, value):
        self.board.ui = value & 31


class Board:
    def __init__(self, files, top, defines=(), half=5, **inputs):
        """`half`: clocks per half period of the host's SCK. `inputs`: levels of the bench's inputs."""
        self.sim, self.half, self.n = Sim(files, top, defines), half, 0
        self.spi, self.ui = CSN, 0
        self.watch, self.waves = {}, {}         # name -> how to read it, name -> [(ns, level)]
        self.every_clock = []                   # called after each clock
        self.host = Host(self)
        for n, v in inputs.items():
            setattr(self.sim, n, v)
        self.sim.rst_n = 0
        self.clock(10)
        self.sim.rst_n = 1
        self.clock(5)

    @property
    def ns(self):
        return self.n * CLOCK_NS

    def record(self, **wires):
        for name, read in wires.items():
            self.watch[name], self.waves[name] = read, [(self.ns, read(self.sim))]

    def clock(self, n=1):
        s = self.sim
        for _ in range(n):
            s.ui_in = self.spi | self.ui
            s.clock()
            self.n += 1
            for name, read in self.watch.items():
                v, w = read(s), self.waves[name]
                if v != w[-1][1]:
                    w.append((self.ns, v))
            for f in self.every_clock:
                f(s)

    def until(self, condition, limit, what="the bench"):
        for _ in range(limit):
            if condition(self.sim):
                return
            self.clock()
        raise AssertionError(f"{what}: nothing after {limit} clocks")

    def transfer(self, data):
        out = []
        self.spi = 0
        self.clock(self.half)
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                self.spi = MOSI if byte >> i & 1 else 0
                self.clock(self.half)
                v = v << 1 | self.sim.uo_out >> 7
                self.spi |= SCK
                self.clock(self.half)
                self.spi &= ~SCK
            out.append(v)
        self.clock(self.half)
        self.spi = CSN
        self.clock(self.half)
        return out

    def write(self, addr, words):
        run(self.host.write(addr, words))

    def read(self, addr, n=1):
        return run(self.host.read(addr, n))

    def setup_engine(self, *a, **k):
        run(self.host.setup_engine(*a, **k))
