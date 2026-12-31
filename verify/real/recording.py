"""Recordings of real wires (sigrok sessions): read them, cut them, put them on the chip's pins, and ask sigrok what they say."""

import math
import os
import random
import re
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../../test")]

from design import CHIP, TOP  # noqa: E402
from lib.board import CLOCK_NS, Board, R  # noqa: E402
from lib.needs import needs  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

DUMPS = os.environ.get("SIGROK_DUMPS", "sigrok-dumps")          # https://github.com/sigrokproject/sigrok-dumps
UNITS = {"mHz": 1e-3, "": 1, "Hz": 1, "kHz": 1e3, "MHz": 1e6, "GHz": 1e9}


def collection():
    """The folder with the recordings"""
    return needs(DUMPS, "sigrok's recordings: git clone https://github.com/sigrokproject/sigrok-dumps and set SIGROK_DUMPS to the folder")


class Recording:
    """`edges`: at most so many changes of the lines are used, the rest is cut off"""

    def __init__(self, path, lines, edges=20000):
        """`lines`: names of the channels, for the chip's inputs from 0 on. A name with ~ in front is turned round;
        "" stays low, "~" high."""
        self.path, self.names = path, [n.lstrip("~") for n in lines]
        z = zipfile.ZipFile(path if os.path.isabs(path) else os.path.join(DUMPS, path))
        self.meta = z.read("metadata").decode()
        number, unit = re.search(r"samplerate\s*=\s*([\d.]+)\s*(\w*)", self.meta).groups()
        self.rate = float(number) * UNITS[unit]
        size = re.search(r"unitsize=(\d+)", self.meta)
        self.size = int(size[1]) if size else 1
        probes = {n.strip(): int(i) - 1 for i, n in re.findall(r"probe(\d+)\s*=\s*(.*)", self.meta)}
        at = [probes.get(n) if n else None for n in self.names]
        if any(n and p is None for n, p in zip(self.names, at)):
            raise KeyError(f"{self.names} not all among {list(probes)}")
        parts = sorted((n for n in z.namelist() if n.startswith("logic-1")), key=lambda n: int(n.split("-")[2]) if n.count("-") > 1 else 0)
        self.raw, self.runs, last, start = b"", [], None, 0          # runs: (first sample, level of the lines)
        for n in parts:
            raw = z.read(n)
            self.raw += raw
            count = len(raw) // self.size
            level = bytearray(count)
            for line, p in enumerate(at):
                if p is None:
                    continue
                plane = raw[p // 8::self.size][:count].translate(bytes((v >> p % 8 & 1) << line for v in range(256)))
                level = plane if not any(level) else (int.from_bytes(level, "little") | int.from_bytes(plane, "little")).to_bytes(count, "little")
            for m in re.finditer(rb"(.)\1*", bytes(level), re.S):
                if m[0][0] != last:
                    last = m[0][0]
                    self.runs.append((start + m.start(), last))
            start += count
            if len(self.runs) > edges:
                break
        self.samples = start
        if len(self.runs) > edges:
            self.samples = self.runs[edges][0]
            self.runs = self.runs[:edges]
        self.turn = sum(1 << i for i, n in enumerate(lines) if n[:1] == "~")

    def end_at_rest(self, clocks):
        """Cuts the recording off in its last pause of at least so many clocks, if there is one in its second half"""
        ends = [s for s, _ in self.runs[1:]] + [self.samples]
        least = clocks * CLOCK_NS * self.rate / 1e9
        for i in range(len(self.runs) - 1, len(self.runs) // 2, -1):
            if ends[i] - self.runs[i][0] >= least:
                self.samples, self.runs = ends[i], self.runs[:i + 1]
                return

    def damage(self, rng):
        """One line misses one pulse somewhere in the middle half, for the chip only"""
        n = len(self.runs)
        i = rng.randrange(n // 4 + 1, 3 * n // 4 + 1)
        line = rng.choice([1 << b for b in range(8) if (self.runs[i][1] ^ self.runs[i - 1][1]) >> b & 1])
        was, runs = self.runs[i - 1][1] & line, self.runs
        while i < n and runs[i][1] & line != was:
            runs[i] = runs[i][0], runs[i][1] ^ line
            i += 1

    def sigrok(self, stack, show=None):
        """[(first sample, last sample, text)] of a decoder stack, on the part that is used"""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cut.sr")
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                z.writestr("version", "2")
                z.writestr("metadata", re.sub(r"(?m)^(total analog|analog).*\n", "", self.meta))
                z.writestr("logic-1-1", self.raw[:self.samples * self.size])
            r = subprocess.run(["sigrok-cli", "-i", path, "-P", stack, "--protocol-decoder-samplenum", *(["-A", show] if show else [])],
                               capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise RuntimeError(r.stderr[-300:])
        return [(int(a), int(b), t) for a, b, t in re.findall(r"(?m)^(\d+)-(\d+) [^:]*: (.*)$", r.stdout)]

    def play(self, b, drive, quiet, rest=None, phase=0.0, idle=3000):
        """Every change at the chip's clock after it. Pauses longer than `idle` clocks are cut to that. In a pause of at least `quiet` clocks
        `rest` is called with the number of changes since the last call; it may take its time."""
        at, since = 0, 0
        ends = [s for s, _ in self.runs[1:]] + [self.samples]
        k = 1e9 / self.rate / CLOCK_NS
        for (_, level), end in zip(self.runs, ends):
            until = max(at, math.ceil(end * k + phase))
            drive(level ^ self.turn)
            b.clock(min(until - at, idle))
            since += 1
            if rest and until - at >= quiet and rest(since):
                since = 0
            at = until


FIRST, LAST = 32, 512
LOGGER = """
        li   r4, 32
loop:   waitev EVENT
        in   r1, FIFO
        st   r1, [r4]
        addi r4, r4, 1
        addi r6, r6, 1
        st   r6, [r0+31]                ; words so far
        mov  r3, r4
        shri r3, 9
        beq  loop
        li   r4, 32
        b    loop
"""


class Listener:
    """The chip with programs that only listen, and a ring in its memory that the host empties when the wires are quiet"""

    def __init__(self, engines, event=0, firmware=None):
        """`engines`: {number: (program, settings)}, `event`: the engine whose words are kept. `firmware`: instead of the
        plain logger; it writes the ring from r4 on and leaves the number of words at 31."""
        self.b = b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        b.ui = 0
        code, _ = basm(firmware or LOGGER, consts={"EVENT": 1 << event, "FIFO": R.eng(event, R.E_RXFIFO) & 0xFF})
        assert len(code) < FIRST, len(code)
        b.write(R.SRAM_BASE, code + [0] * (FIRST - len(code)))
        for e, (program, settings) in engines.items():
            b.setup_engine(e, program, **settings)
        self.engines, self.words, self.lost = sum(1 << e for e in engines), [], False

    def start(self, level):
        self.b.ui = level
        self.b.clock(20)
        self.b.write(R.glob(R.G_CTRL), 0x100 | self.engines)
        self.b.clock(100)

    def drain(self, since=1 << 30, least=150):
        if since < least:
            return False
        n = self.b.read(R.SRAM_BASE + 31) - len(self.words) & 0xFFFF
        self.lost |= n > LAST - FIRST
        for _ in range(min(n, LAST - FIRST)):
            self.words.append(self.b.read(R.SRAM_BASE + FIRST + len(self.words) % (LAST - FIRST)))
        return True

    def hear(self, rec, quiet, seed=0, idle=3000, least=150):
        self.start(rec.runs[0][1] ^ rec.turn)

        def drive(v):
            self.b.ui = v
        rec.play(self.b, drive, quiet, lambda n: self.drain(n, least), random.Random(seed).uniform(0, 20), idle)
        self.b.clock(idle)
        self.drain()
        if self.lost:
            raise RuntimeError("the ring was too small")
        return self.words
