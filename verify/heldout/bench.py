"""The chip with its pins wired as on a board, four engines to load, and sigrok to read what happened."""

import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.join(HERE, ".."), os.path.join(HERE, "../cores")) if p not in sys.path]
from lib.board import CLOCK_NS, Board, R  # noqa: E402
from fuzz.design import CHIP, TOP  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

UIO, UO, HIGH = 0, 8, 14            # pin numbers: UIO + 0..7 are pulled up, UO + 0..5 are outputs only, HIGH is a pull-up alone

# Fed from memory: words from BUF on go to engine 0's queue as it empties, N of them
PUMP = """
      li r1, BUF
      li r2, N
loop: in r3, 11
      andi r3, 64
      bne loop
      ld r4, [r1+0]
      out r4, 12
      addi r1, r1, 1
      addi r2, r2, -1
      bne loop
      halt
"""


class Bench(Board):
    def __init__(self, seed=1, spoil=None, slow=0):
        """`spoil(pins, wires)` may change the record before sigrok sees it. `slow`: the host pauses up to so many us before a word."""
        self.rng, self.spoil, self.slow = random.Random(seed), spoil, slow
        self.pauses = random.Random(f"pauses {seed}")
        self.listen, self.heard = None, []              # an engine whose words are collected while the host waits
        self.programs, self.results = {}, []            # engine -> longest program, [(lines read, lines wanted)]
        self.ties = []                                  # pairs of open-drain pins that the board connects
        self.restart()

    def restart(self):
        self.pins = []
        super().__init__(CHIP, TOP, uio_in=0xFF, ena=1)

    def expect(self, decoder, wires, show, unit, want, **kw):
        self.results.append((self.sigrok(decoder, wires, show, unit, **kw), want))

    def levels(self):
        s = self.sim
        out, oe = s.uio_out, s.uio_oe
        v = (out & oe | ~oe & 0xFF) | (s.uo_out & 0x3F) << 8 | 1 << HIGH
        for x, y in self.ties:
            if not v >> x & v >> y & 1:
                v &= ~(1 << x | 1 << y)
        return v

    def clock(self, n=1):
        s = self.sim
        s.ui_in = self.spi | self.ui
        while n > 0:
            k = s.quiet(n)
            n -= k
            self.n += k
            v = self.levels()
            if not self.pins or self.pins[-1][1] != v:
                self.pins.append((self.n, v))
                s.uio_in = v & 0xFF

    def wait(self, us):
        self.clock(round(us * 60))

    def engine(self, e, text, tick, out={}, read={}, od=(), inv=(), bits=16, rx_bits=16, lsb=False, autopull=True, autopush=False,
               start={}, **code):
        """`tick` in ns. `out`: lane -> pin it drives, `read`: lane -> pin it reads (else the pin it drives).
        `start`: lane levels before the program runs."""
        prog = assemble(text)
        self.programs[e] = max(self.programs.get(e, 0), len(prog.words))
        div = round(tick / CLOCK_NS * 256)
        pin = [read.get(i, out.get(i, 0)) for i in range(4)]
        ss = code.pop("ss", 0)
        self.setup_engine(e, prog, div=div >> 8, frac=div & 255, shift=R.shift_cfg(bits, rx_bits, lsb, lsb, autopull, autopush),
                          code=R.code_cfg(**code), sscfg=ss, lanein0=R.lane_in(pin[0], pin[1]), lanein1=R.lane_in(pin[2], pin[3]),
                          lanecfg=R.lane_cfg({i: {"od"} if i in od else {"oe", "inv_out"} if i in inv else {"oe"} for i in out}))
        self.write(R.eng(e, R.E_FLAGS + 1), sum(start.get(i, 1) << i for i in range(4)))
        for i, p in out.items():
            self.write(R.glob(R.G_PINSEL) + p, R.pinsel(e, i))

    def go(self, *engines, pump=False):
        self.write(R.glob(R.G_CTRL), sum(1 << e for e in engines) | (0x500 if pump else 0))

    def record(self):
        """Forget what the wires did so far."""
        self.pins = [(self.n, self.levels())]

    def pump(self, words):
        buf = 32
        assert len(words) <= 512 - buf
        code, _ = basm(PUMP, consts={"BUF": buf, "N": len(words)})
        self.write(R.SRAM_BASE, code)
        self.write(R.SRAM_BASE + buf, words)

    def queued(self, e):
        return self.read(R.eng(e, R.E_STATUS)) >> 8 & 7

    def send(self, *queues):
        """`queues`: (engine, words). The k-th words go out together, in the order given."""
        for k in range(max(len(w) for _, w in queues)):
            for e, w in queues:
                if k < len(w):
                    while self.queued(e) == 4:
                        self.idle(2)
                    if self.slow:
                        self.wait(self.pauses.uniform(0, self.slow))
                    self.write(R.eng(e, R.E_TXFIFO), w[k])
            self.idle(0)

    def drained(self, *engines, limit_us=2e5):
        end = self.n + limit_us * 60
        while any(self.queued(e) for e in engines):
            assert self.n < end, "an engine does not take its words"
            self.idle(20)

    def idle(self, us):
        self.wait(us)
        if self.listen is not None:
            self.heard += self.received(self.listen)

    def received(self, e):
        out = []
        while self.read(R.eng(e, R.E_STATUS)) >> 11 & 7:
            out.append(self.read(R.eng(e, R.E_RXFIFO)))
        return out

    def sigrok(self, decoder, wires, show, unit, stretch=1):
        """What a decoder says about the recorded wires. `unit`: ns per sample.
        `stretch`: sigrok is told that a clock lasts so many times longer, for a protocol too slow to simulate."""
        pins = self.spoil(self.pins, wires) if self.spoil else self.pins
        t0 = pins[0][0]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "w.vcd")
            with open(path, "w") as f:
                f.write("$timescale 1 ns $end\n$scope module b $end\n")
                f.write("".join(f"$var wire 1 {chr(40 + i)} {n} $end\n" for i, n in enumerate(wires)))
                f.write("$upscope $end\n$enddefinitions $end\n")
                last = None
                for t, v in pins:
                    lv = [v >> p & 1 for p in wires.values()]
                    if lv != last:
                        f.write(f"#{round((t - t0) * CLOCK_NS * stretch)}\n" + "".join(f"{b}{chr(40 + i)}\n" for i, b in enumerate(lv)))
                        last = lv
                f.write(f"#{round((self.n - t0) * CLOCK_NS * stretch)}\n")
            name, *options = decoder.split(":")
            stack = ":".join([name] + options + [f"{n}={n}" for n in wires])
            def cli(*a):
                r = subprocess.run(["sigrok-cli", *a], capture_output=True, text=True, timeout=300)
                assert r.returncode == 0 and "srd:" not in r.stderr, r.stderr[-600:]
                return r
            # Through a file of sigrok's own, because some decoders want the sample rate before the first sample
            cli("-i", path, "-I", f"vcd:downsample={unit}", "-o", path + ".sr")
            r = cli("-i", path + ".sr", "-P", stack, "-A", show)
        return [line.split(": ", 1)[1] for line in r.stdout.splitlines() if ": " in line]
