"""The bit-engine program store (braavos_store) keeps every word: a faithful 32x16 memory.

braavos_store is not built from flip-flops. To save area it is 32 words of LATCH, each with its own
clock gate, and one registered write port -- so a write becomes readable one clock later than a plain
flop RAM would give it. That trick is exactly where a memory quietly loses or corrupts a word: a gate that
opens for the wrong word, a datapath that is not stable while a word is open, an off-by-one address.

This is the simulation cross-check: the real store in Verilator beside an independent flop-based reference
with the one documented cycle of write latency, over directed hazards and long random traffic, with the
faults a latch memory is prone to each caught. It is NOT the real guarantee, and it is not complete: the
bench holds the inputs still for a whole clock and reads only while nobody writes, so some latch faults slip
it (a data latch open while the clock is high, registers on the falling edge, a read that goes wrong while
its word is written). always.py is the proof -- it turns the latches into logic with `clk2fflogic` and shows
the store equal to the flop version (../samechip/store.v) at every moment, refusing all of those. Keep both.

Runs on any chip's src via VERIFY_SRC (so it holds on 26efc2d too)."""

import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

from lib.sim import Sim  # noqa: E402

SRC_DIR = os.environ.get("VERIFY_SRC") or os.path.join(HERE, "..", "..", "src")
SRC = os.path.abspath(os.path.join(SRC_DIR, "braavos_store.v"))
WORDS, MASK = 32, 0xFFFF


class Ram:
    """The reference: a plain 32x16 memory whose write port is one cycle deep.

    A write (we, addr, data) presented at a clock is captured, and lands in the word at the NEXT clock --
    the one cycle the latch store adds over a flop RAM. The read port is combinational (the current word)."""

    def __init__(s):
        s.mem = [0] * WORDS
        s.pending = None                                          # a write captured last clock, not yet applied

    def clock(s, we, waddr, wdata):
        if s.pending is not None:                                 # apply the previously captured write first
            a, d = s.pending
            s.mem[a] = d & MASK
        s.pending = (waddr % WORDS, wdata & MASK) if we else None

    def read(s, raddr):
        return s.mem[raddr % WORDS]


class Store:
    """The real latch store, as a Verilog object, on whatever source `change` gives."""

    def __init__(s, change=None):
        s.sim = Sim([_source(change)], "braavos_store")

    def clock(s, we, waddr, wdata):
        sim = s.sim
        sim.we, sim.waddr, sim.wdata = we, waddr % WORDS, wdata & MASK
        sim.clock()
        sim.we = 0

    def read(s, raddr):
        s.sim.raddr = raddr % WORDS
        s.sim.settle()
        return s.sim.rdata


def _source(change):
    """The store source, optionally with one planted fault (old, new) patched into a temp copy."""
    if not change:
        return SRC
    text = open(SRC).read()
    assert text.count(change[0]) == 1, change
    path = os.path.join(tempfile.mkdtemp(), "braavos_store.v")
    open(path, "w").write(text.replace(*change))
    return path


def run(ops, change=None):
    """Drive a list of (we, waddr, wdata, raddr) through the store and its reference in lock-step.

    -> the list of clocks where the store's read disagrees with the reference (empty = faithful)."""
    store, ram, bad = Store(change), Ram(), []
    for k, (we, wa, wd, ra) in enumerate(ops):
        store.clock(we, wa, wd)
        ram.clock(we, wa, wd)
        got, want = store.read(ra), ram.read(ra)
        if got != want:
            bad.append((k, ra, got, want))
    return bad


def traffic(seed, n=400, words=WORDS):
    """Random writes (about half the clocks) and reads, the reads biased to words just written."""
    r, ops, written = random.Random(seed), [], [0]
    for _ in range(n):
        we = int(r.random() < 0.5)
        wa = r.randrange(words)
        wd = r.randrange(1 << 16)
        if we:
            written.append(wa)
        ra = r.choice(written) if r.random() < 0.7 else r.randrange(words)
        ops.append((we, wa, wd, ra))
    return ops


# the faults a latch memory is prone to, each as a source edit; every one must make `run` report a mismatch
FAULTS = {
    "the gate opens for every word": (".en(we_q & (waddr_q == w))", ".en(we_q)"),
    "writes land one word over": ("(waddr_q == w)", "(waddr_q == w + 1)"),
    "the word takes the raw input, not the stable copy": ("if (gclk) word = wdata_l", "if (gclk) word = wdata"),
    "the write enable is dropped": ("we_q <= we;", "we_q <= 1'b0;"),
    "the read is off by one": ("assign rdata = mem[raddr];", "assign rdata = mem[raddr ^ 5'd1];"),
    "the data register does not load": ("wdata_q <= wdata;", "wdata_q <= wdata_q;"),
}
