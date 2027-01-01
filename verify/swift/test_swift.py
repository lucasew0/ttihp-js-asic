"""The commands of early/ and greet/ in one (swift.patch): a computer that takes MISO when SCK rises, over pads that take their time."""

import os
import random

import pytest

import forgets
import proofs
import rate
from braavos.bitasm import assemble as bits
from lib.prove import Counterexample
from talk import SLOW, T, Computer, R, Wire, exchange, words, write

QUIET, G = R.shift_cfg(autopush=False, autopull=False), R.glob(R.G_CTRL)
READ, FILL, FETCH = 0x0B, 0x1A, 0x1B
FAST = dict(period=6 * T, rest=200)


def ask(command, address, data=()):
    return [command, address >> 8, address & 255, *data]


def test_proofs():
    assert (proofs.old(), proofs.writes(), proofs.same(), proofs.queue(), forgets.prove(**proofs.NEW)) == (22, 18, 30, 21, 23)
    for broken in proofs.CONTROLS:
        with pytest.raises(Counterexample):
            broken()


@pytest.mark.parametrize("wrong", [("bus_spec <= bidx[0];", "bus_spec <= 1'b1;"), ("early ? {addr[15:8], byte_in} : addr; bus_spec <= 1'b1;", "addr; bus_spec <= 1'b1;"),
                                   ("if (!stay) begin", "if (1'b1) begin"), ("(byte_no[1:0] == 2'd3 && is_read && stay)", "(bidx == 4'd3 && is_read && stay)")])
def test_the_proof_sees_mistakes(wrong, tmp_path, monkeypatch):
    text = open(os.path.join(proofs.SRC, "braavos_host_spi.v")).read()
    assert text.count(wrong[0]) == 1
    (tmp_path / "braavos_host_spi.v").write_text(text.replace(*wrong))
    monkeypatch.setattr(proofs, "SRC", str(tmp_path))
    with pytest.raises(Counterexample):
        proofs.queue()


@pytest.mark.parametrize("division", (5, 6, 8, 20))
def test_the_usual_messages(division):
    """0x0A and 0x0B carry words into the memory and out of it"""
    for i in range(12):
        c, w = Computer(division * T), Wire(phase=i * T / 12, seed=i)
        c.command = READ
        message = c.message
        c.message = lambda data, t, cut=None: message([data[0] | 8, *data[1:]], t, cut)
        assert exchange(w, c, random.Random(i), rounds=1) == (0, 0)


def filled(w, there, waiting):
    """The four engines rest, with so many words in their queues"""
    slow = Computer(**SLOW)
    for e in range(4):
        code = bits("push\n" * there[e] + "halt")
        for a, v in {R.E_START: 0, R.E_WRAP: code.wrap, R.E_DIV_INT: 1, R.E_SHIFT: QUIET}.items():
            w.talk(slow, write(R.eng(e, a), [v]))
        w.talk(slow, write(R.BANK_BASE + 32 * e, code.words))
        for i in range(waiting[e]):
            w.talk(slow, write(R.eng(e, R.E_TXFIFO), [i]))
    w.talk(slow, write(G, [0x0F]))


@pytest.mark.parametrize("seed", range(6))
def test_the_greeting_is_true(seed):
    """as this computer reads it: byte 1 and 3, and byte 2, which speaks of the queues that the command is for"""
    r = random.Random(seed)
    there, waiting = [[r.randrange(5) for _ in range(4)] for _ in range(2)]
    w, c = Wire(phase=r.random() * T, seed=seed), Computer(**FAST)
    filled(w, there, waiting)
    two = lambda b: [b & 7, b >> 3 & 7]
    for command in (READ, FETCH):
        a = w.talk(c, ask(command, 0x8081, [0]))
        assert two(a[1]) == waiting[2:] and two(a[2]) + two(a[3]) == there
    for command in (0x0A, FILL):
        a = w.talk(c, ask(command, 0x1FF, [0]))
        assert two(a[2]) + two(a[1]) == waiting and a[2] >> 6 == 3


@pytest.mark.parametrize("engine", range(4))
def test_fill_and_fetch(engine):
    """Four words into a queue with one message, through the engine, and out of the other one with one message"""
    w, c, slow, r = Wire(phase=engine * T / 4, seed=engine), Computer(**FAST), Computer(**SLOW), random.Random(engine)
    for a, v in {R.eng(engine, R.E_START): 0, R.eng(engine, R.E_WRAP): 1, R.eng(engine, R.E_DIV_INT): 16, R.eng(engine, R.E_LANECFG): R.lane_cfg({0: {"oe"}}),
                 R.eng(engine, R.E_SHIFT): R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False), R.eng(engine, R.E_LANEIN0): R.lane_in(R.LOOP_UO(engine)),
                 R.glob(R.G_PINSEL) + R.uo(engine): R.pinsel(engine, 0)}.items():
        w.talk(slow, write(a, [v]))
    w.talk(slow, write(R.BANK_BASE + 32 * engine, bits(".wrap_target\nout l0 tsr\nin l0\n.wrap").words))
    want = [r.getrandbits(16) for _ in range(4)]
    w.talk(c, ask(FILL, R.eng(engine, R.E_TXFIFO), [x for v in want for x in (v >> 8, v & 255)]))
    a = w.talk(c, ask(FILL, 0x1FF, [0]))
    assert [a[2] & 7, a[2] >> 3 & 7, a[1] & 7, a[1] >> 3 & 7][engine] == 4
    w.talk(slow, write(G, [1 << engine]))
    w.run([], w.now + 3000 * T)
    w.now += 3000 * T
    assert words(w.talk(c, ask(FETCH, R.eng(engine, R.E_RXFIFO), [0] * 9))) == want


@pytest.mark.parametrize("engine", range(4))
def test_several_megabits(engine):
    """A computer whose usual commands are right at clk/12 only"""
    assert rate.listen(14, rate.host(6), "swift", engine, e=engine) and not rate.listen(14, rate.host(12), "usual", engine, e=engine)
    assert not rate.listen(14, rate.host(6), "greet", engine, e=engine)


def test_the_raspberry_pi():
    pytest.importorskip("pioemu")
    assert rate.listen(14, rate.host(6, program=True), "swift", 5) and not rate.listen(40, rate.host(12, program=True), "usual", 5)
