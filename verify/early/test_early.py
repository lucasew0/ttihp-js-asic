"""The chip with a second read command, 0x0B, that puts every bit on MISO half a period of SCK earlier (early.patch)."""

import random

import pytest

import forgets
import proofs
from lib.prove import Counterexample
from talk import PADS, SLOW, T, Computer, R, Wire, exchange, read, write

USUAL, FAST = 0x03, 0x0B
PHASES = 12


def share(computer, command, delay=PADS):
    """Of 12 phases of the chip's clock: at how many is everything read right"""
    computer.command = command
    return sum(not exchange(Wire(phase=i * T / PHASES, seed=i, delay=delay), computer, random.Random(i), rounds=1)[1] for i in range(PHASES))


def test_proofs():
    assert proofs.old() == 22 and proofs.same() == 32
    for broken in (lambda: proofs.old(never=False), lambda: proofs.same(command=False), forgets.prove):
        with pytest.raises(Counterexample):
            broken()
    assert forgets.prove(commands=(USUAL, FAST)) == 23


@pytest.mark.parametrize("division", (5, 6, 8, 10, 20, 100))
def test_twice_as_fast(division):
    """MISO taken when SCK rises, as every SPI host does, 20 ns in the pads"""
    assert share(Computer(division * T), FAST) == PHASES
    assert (share(Computer(division * T), USUAL) == PHASES) == (division >= 10)


def test_slow_pads():
    assert share(Computer(5 * T), FAST, 30) == PHASES > share(Computer(5 * T), FAST, 40)
    assert share(Computer(6 * T), FAST, 40) == PHASES


def test_the_price():
    """Who takes MISO when SCK falls again gets the next bit, so the computer has to choose its command"""
    assert share(Computer(10 * T, 10 * T), USUAL) == PHASES and share(Computer(10 * T, 10 * T), FAST) == 0


def test_the_raspberry_pi():
    pytest.importorskip("pioemu")
    from hosts import AT_THE_RISE, Pio, pl022
    usual_program = lambda cycles: Pio(AT_THE_RISE, cycles, T / 2)
    assert [share(usual_program(c), USUAL) for c in (12, 16, 24)] == [0, 0, 12] and [share(usual_program(c), FAST) for c in (12, 16, 24)] == [12] * 3
    assert share(pl022(6 * T, 3), FAST) == PHASES > share(pl022(6 * T, 3), USUAL)


def test_queues_and_the_old_command():
    """A word leaves the queue once, whichever command reads it; the words after the first one are looked at only"""
    from braavos.byteasm import assemble
    code = assemble("ldi r1, 0x10\nout r1, 0xB0\nldi r1, 0x20\nout r1, 0xB0\nldi r1, 0x30\nout r1, 0xB0\nhalt")[0]
    for commands in ((USUAL, FAST, USUAL), (FAST, USUAL, FAST), (FAST,) * 3):
        w, c = Wire(seed=3), Computer(**SLOW)
        w.talk(c, write(0, code))
        w.talk(c, write(R.glob(R.G_CTRL), [0x500]))
        for command, word in zip(commands, (0x10, 0x20, 0x30)):
            c.command = command
            assert read(w, c, R.glob(R.MBOX), 3)[0] == word
        c.command = FAST
        assert read(w, c, 0x8081) == [0xC401]
