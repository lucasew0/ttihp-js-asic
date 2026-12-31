"""Two things at once do what they do one after the other: for every state of every block, and each planted fault is found"""

import functools
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import atonce  # noqa: E402
import order  # noqa: E402

PAIRS = [("write",), ("take",), ("start",), ("stop",), ("start", "write"), ("stop", "write"), ("start", "take"), ("stop", "take"), ("start", "stop")]
RUN = (0x100, 0x200, 0x300, 0x400, 0x500, 0x600, 0x700)          # G_CTRL: 0x100 starts the byte-engine, 0x200 stops it, 0x400 resets it


@pytest.mark.parametrize("events", PAIRS, ids="+".join)
def test_the_bit_engine(events):
    """whatever it executes, with any registers, queues and pins; also standing (None)"""
    assert {op: x for op in [*atonce.OPS, None] if (x := atonce.engine(op, events))} == {}


def test_the_checksum_units():
    assert atonce.crc() is None


def test_two_orders_are_needed():
    """the control of the rule itself: with one order alone, whichever, the good chip fails"""
    for one in (("instruction", "write"), ("write", "instruction")):
        assert atonce.engine("IN", ("write",), want=lambda events: [one])


def meetings(op, itself=False, files=tuple(atonce.CHIP), values=RUN):
    return {(op, hex(v), d) for v in values for d in range(atonce.LAST) if atonce.meeting(op, d, v, files, itself)}


@functools.lru_cache(None)
def everything(repaired):
    files = tuple(order.repaired()) if repaired else tuple(atonce.CHIP)
    with ProcessPoolExecutor(4) as pool:
        return set().union(*pool.map(functools.partial(meetings, files=files), range(16)))


HALT = {(15, "0x100", 4), (15, "0x500", 3)}


def test_the_byte_engine():
    """All sixteen kinds of instruction, every start, stop and reset, on each of eleven clocks. What is left are the two faults of the halt
    that verify/order found by running the chip and by luck; here nothing pointed to them."""
    assert everything(False) == HALT


def test_the_repaired_byte_engine():
    assert everything(True) == set()


def test_a_program_that_starts_itself():
    """A program that writes its own start bit (useless: it runs) can undo a stop. Seen by the proof, and on the running chip."""
    assert {v for _, v, _ in meetings(7, itself=True)} == {"0x200", "0x300", "0x500", "0x600", "0x700"}
    b = order.Board(order.CHIP, order.TOP, uio_in=0xFF, ena=1)
    ctrl, goes_on = order.R.glob(order.R.G_CTRL), {}
    for own in (0x100, 0x000):
        b.write(0, order.byteasm(f"li r1, {own}\nw: out r1, {order.R.G_CTRL}\nb w")[0])
        fresh = b.sim.snapshot()
        goes_on[own] = 0
        for gap in range(40):
            b.sim.restore(fresh)
            b.write(ctrl, [0x500])
            b.clock(200 + gap)
            b.write(ctrl, [0x200])
            b.clock(50)
            goes_on[own] += b.read(ctrl) >> 8 & 1
    assert goes_on[0x100] > 10 and goes_on[0] == 0


@pytest.mark.parametrize("name", atonce.PLANTS)
def test_planted(name, monkeypatch):
    monkeypatch.setattr(atonce, "CALM", ["rd1", "rd2"])               # the host loads nothing at first: quicker, and an example is an example
    where, file, old, new = atonce.PLANTS[name]
    files = atonce.files_with({file: [(old, new)]})
    if where == "engine":
        assert any(atonce.engine(op, (e,), files) for e in ("write", "take", "stop") for op in ("OUT", "IN", "JMP"))
    elif where == "crc":
        assert atonce.crc(files)
    else:
        assert meetings(4, files=files, values=(0x200, 0x400))
