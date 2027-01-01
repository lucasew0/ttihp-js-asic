"""An engine sees whether a checksum is right (sum.patch): lane inputs 14 and 15"""

import random
from types import SimpleNamespace

import pytest

import proofs
import reply
from lib.prove import Counterexample
from braavos import regs as R
from braavos.bitasm import assemble
from world import Board


def test_proofs():
    assert (proofs.unit(), proofs.top(), proofs.sees()) == (23, 165, 32)
    with pytest.raises(Counterexample):
        proofs.top(False)


@pytest.mark.parametrize("seed", range(20))
def test_an_answer_that_depends_on_the_sum(seed):
    """A made-up checksum each: 6 clocks after the message instead of 37, silence after a damaged one"""
    assert reply.trial("alone", seed) == ([6] * 8, 0, 0)
    assert reply.trial("usual", seed) == ([37] * 8, 0, 0)


def test_another_sum_is_not_right():
    r = random.Random(5)
    rule = reply.Rule(r)
    b = reply.board(rule, "alone")
    b.write(R.glob(R.CRC0 + 4), rule.good ^ 1)
    assert all(reply.ask(b, rule.seal([r.randrange(2) for _ in range(30)]), 8, 10, 200) is None for _ in range(8))


def test_an_address_of_sixteen_bits():
    """With the polynomial 1 the unit holds the bits themselves: an engine knows its address, or any pattern of up to 16 bits, without the byte-engine"""
    r = random.Random(6)
    for _ in range(4):
        mine = r.randrange(1 << 16)
        b = reply.board(SimpleNamespace(width=16, reflect=0, poly=1, init=0, good=mine), "alone")
        for other in [mine, *(mine ^ 1 << k for k in range(16)), *(r.randrange(1 << 16) for _ in range(8)), mine]:
            assert (reply.ask(b, [other >> k & 1 for k in range(15, -1, -1)], 8, 10, 100) is not None) == (other == mine)


@pytest.mark.parametrize("unit", (0, 1))
def test_three_clocks(unit):
    """After the clock that sampled a bit. Not with 17 bits and more"""
    seen = {}
    for width in (16, 17):
        b = Board(4)
        b.write(R.BANK_BASE + 32 * 2, *assemble("crcinit rx\nin l1 crc\n" + "in l3\n" * 15 + "push\nhalt").words)
        for a, v in {R.E_START: 0, R.E_WRAP: 20, R.E_DIV_INT: 1, R.E_SHIFT: R.shift_cfg(rx_bits=16, autopush=False, autopull=False), R.E_LANEIN0: 16 << 8, R.E_LANEIN1: 14 + unit << 8}.items():
            b.write(R.eng(2, a), v)
        b.write(R.glob(R.CRC1 if unit else R.CRC0), width - 1 | 1 << 6 | 2 << 7 | 1 << 9, 0x1235, 0, 0, 0x1235)
        b.ui = 1
        b.clock(5)
        b.write(R.glob(R.G_CTRL), 4)
        b.clock(100)
        seen[width] = f"{b.read(R.eng(2, R.E_RXFIFO))[0]:016b}"[::-1]                  # the first bit first
    assert seen[16].count("1") > 10 and seen[17][1:] == "0" * 15
    assert seen[16][1:].index("1") == 2                         # the bit itself is the first of the 16, the next three are one to three clocks later
