"""The chip that says how full its queues are while the host is still asking, and has two commands for queues (greet.patch)."""

import random

import pytest

import forgets
import proofs
import stream
from braavos.bitasm import assemble as bits
from braavos.byteasm import assemble as code
from lib.prove import Counterexample
from stream import CHIP, FETCH, FILL, READ, TOP, WRITE, Board, R, greeting, talk, words

MAIL, G = R.glob(R.MBOX), R.glob(R.G_CTRL)


def test_proofs():
    assert proofs.old() == 24 and proofs.queue() == 22 and forgets.prove(**proofs.NEW) == 23
    for broken in (lambda: proofs.old(never=False), lambda: proofs.queue(command=False), lambda: forgets.prove(quiet_clock=False, **proofs.NEW)):
        with pytest.raises(Counterexample):
            broken()


@pytest.mark.parametrize("seed", range(6))
def test_the_greeting_is_true(seed):
    """Every queue filled to some height; the first four bytes of a message, whatever it is, against the registers"""
    r, b = random.Random(seed), Board(CHIP, TOP, half=r_half(seed))
    there, waiting = [[r.randrange(5) for _ in range(4)] for _ in range(2)]
    for e in range(4):
        b.setup_engine(e, bits("push\n" * there[e] + ("irq\n" if e == seed else "") + "halt"), div=1, shift=R.shift_cfg(autopush=False, autopull=False))
    for e in range(4):
        b.write(R.eng(e, R.E_TXFIFO), []) if not waiting[e] else talk(b, FILL, R.eng(e, R.E_TXFIFO), [0x5A] * 2 * waiting[e])
    b.write(G, [0x00F])
    b.clock(200)
    mail, to_chip, host_irq, runs = r.randrange(5), r.randrange(5), r.randrange(2), seed % 2
    b.write(0, code("ldi r1, 7\n" + "out r1, 0xB0\n" * mail + ("here: b here" if runs else "halt"))[0])
    b.write(G, [0x500])
    b.clock(200)
    b.write(R.glob(0xB2), [host_irq])
    if to_chip:
        talk(b, FILL, MAIL, [1] * 2 * to_chip)
    for command, address in ((READ, G), (WRITE, 0x1FF), (0x77, 0x1234), (FETCH, 0x8081)):
        g = greeting(talk(b, command, address, [0])[:4])
        assert g["there"] == there and g["waiting"] == waiting, g
        assert g["mail"] == min(mail, 3) and g["mail_space"] == {0: 3, 1: 3, 2: 1, 3: 1, 4: 0}[to_chip]
        assert (g["running"], g["host_irq"], g["irq"]) == (runs, host_irq, seed < 4)
    status = [b.read(R.eng(e, R.E_STATUS)) for e in range(4)]
    assert [s >> 11 & 7 for s in status] == there and [s >> 8 & 7 for s in status] == waiting


def r_half(seed):
    return 4 + seed % 3


@pytest.mark.parametrize("engine", range(4))
def test_twice_as_fast(engine):
    """SCK at 7.5 MHz, a bit every 14 clocks: 4.3 Mbit/s"""
    for way in (stream.listen, stream.say):
        assert way(14, 4, True, engine, seed=1)
        assert not way(26, 4, False, engine, seed=1)
        assert not way(11, 4, True, engine, seed=1)


def mailbox(n):
    b = Board(CHIP, TOP, half=4)
    b.write(0, code("".join(f"ldi r1, {16 * k + 16}\nout r1, 0xB0\n" for k in range(n)) + "halt")[0])
    b.write(G, [0x500])
    b.clock(200)
    return b


def test_a_word_leaves_with_its_first_bit():
    """The usual command takes the word as soon as it knows the address, also if the message breaks off then"""
    b = mailbox(4)
    talk(b, FETCH, MAIL, [0])                                   # nothing taken yet
    assert words(talk(b, FETCH, MAIL, [0] * 5)[4:]) == [0x10, 0x20]
    assert words(talk(b, FETCH, MAIL, [0] * 3)[4:]) == [0x30]
    talk(b, READ, MAIL, [0])
    assert greeting(talk(b, READ, G, [0]))["mail"] == 0


def test_who_asks_for_too_much():
    """gets something that was never there, but the queue stays in order, and so does one that is filled too far"""
    b = mailbox(2)
    assert words(talk(b, FETCH, MAIL, [0] * 13)[4:])[:2] == [0x10, 0x20]
    talk(b, FILL, MAIL, [x for w in range(1, 8) for x in (0, w)])
    b.write(0, code("ldi r2, 0x40\nmore: in r1, 0xB0\nst r1, [r2]\naddi r2, r2, 1\nin r1, 0xB1\nandi r1, 7\nbne more\nhalt")[0])
    b.write(G, [0x500])
    b.clock(600)
    assert b.read(0x40, 5)[:4] == [1, 2, 3, 4] and greeting(talk(b, READ, G, [0]))["mail_space"] == 3


def test_one_register_again_and_again():
    """0x13 on a register: a look at it every 16 bits. On the memory: always the same word"""
    b = Board(CHIP, TOP, half=4)
    b.write(0x20, [0xBEEF, 0xCAFE])
    assert words(talk(b, FETCH, 0x20, [0] * 7)[4:]) == [0xBEEF] * 3
    t = words(talk(b, FETCH, R.glob(0xB8), [0] * 9)[4:])        # the timer
    assert [(y - x) & 0xFFFF for x, y in zip(t, t[1:])] == [17 * 8, 16 * 8, 16 * 8]      # the first look comes before the dummy byte
    talk(b, FILL, 0x20, [1, 2, 3, 4])
    assert b.read(0x20, 2) == [0x0304, 0xCAFE]
