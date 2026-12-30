"""The chip as a PS/2 keyboard on computers that behave like real ones (partner/ps2.py)."""

import pytest

from ps2 import R, Host


def starts(h, key):
    h.key(key)
    h.until(lambda: h.wires != (1, 1), 2000, "a key")


def every_place(h, step=46):
    """The computer stops the clock at every place in a key. No key is lost and none comes twice."""
    for us in range(20, 640, step):
        starts(h, 0x1C)
        h.wait(us)
        h.hold()
        h.free()
        h.bytes(0x1C)


def three_times(h):
    """And again before the key has started once more."""
    for us in range(30, 640, 93):
        starts(h, 0x32)
        h.wait(us)
        for _ in range(3):
            h.hold(100)
            h.free()
            h.wait(37)
        h.bytes(0x32)


def busy_computer(h):
    h.hold()
    h.key(0x1C)
    h.wait(3000)
    h.free()
    h.bytes(0x1C)


def once_more(h):
    """0xFE brings the last byte again, but never the keyboard's own 0xFE."""
    h.key(0x1C)
    h.bytes(0x1C)
    h.command(0xFE, 0x1C)
    h.command(0xF2, 0xFA, 0xAB, 0x83)
    h.command(0xFE, 0x83)
    h.command(0xF4, 0xFE, parity=1)
    h.command(0xFE, 0x83)
    h.command(0xF4, 0xFE, stop=0)
    h.command(0, 0xFE, parity=1, stop=0)                        # nothing but zeros


def second_byte(h):
    """Damaged, replaced by another command, or asked about."""
    h.command(0xED, 0xFA)
    h.command(2, 0xFE, parity=1)
    h.command(2, 0xFA)
    assert h.b.read(R.glob(R.MBOX)) == 0xED02
    h.command(0xED, 0xFA)
    h.command(0xEE, 0xEE)
    h.command(0xED, 0xFA)
    h.command(0xFE, 0xFA)
    h.command(7, 0xFA)
    assert h.b.read(R.glob(R.MBOX)) == 0xED07
    h.command(0xF0, 0xFA)
    h.command(0, 0xFA, 2)                                       # which code set? The second
    h.command(0xF3, 0xFA)
    h.command(0x20, 0xFA)


def all_commands(h):
    for c in (0x00, 0x55, 0xEC, 0xEF, 0xF1):
        h.command(c, 0xFE)
    for c in (0xF4, 0xF6, 0xFA):
        h.command(c, 0xFA)


def switched_off(h):
    h.command(0xF5, 0xFA)
    h.key(0x1C)
    h.bytes()
    h.command(0xF4, 0xFA)
    h.key(0x1D)
    h.bytes(0x1D)
    h.command(0xF5, 0xFA)
    h.command(0xFF, 0xFA, 0xAA)
    h.key(0x1D)
    h.bytes(0x1D)


def reset_while_keys_wait(h):
    """The computer resets the keyboard while "A is up" waits, which are two bytes. The second one alone would be "A is down", for ever"""
    for us in (None, 0, 100, 500, 900, 1500, 2500):
        h.key(0x1C)
        h.bytes(0x1C)
        if us is None:
            h.hold()
        h.key(0xF0)
        h.key(0x1C)
        h.wait(us or 0)
        assert h.send(0xFF)
        h.wait(4000)
        assert h.got in ([0xFA, 0xAA], [0xF0, 0xFA, 0xAA], [0xF0, 0x1C, 0xFA, 0xAA]) and not h.errors, (us, h.got, h.errors)
        h.got.clear()
        h.key(0x1D)
        h.bytes(0x1D)


def gives_up(h):
    """The computer stops in the middle of its own command."""
    for i in range(0, 10, 2):
        h.send(0xED, give_up=i)
        h.bytes()
        h.command(0xEE, 0xEE)
        h.send(0xED, give_up=i + 1, slow_us=40)
        h.key(0x1C)
        h.bytes(0x1C)


def impatient(h):
    """The next command comes before the answer to the last one is through."""
    for us in (1, 90, 300, 700, 1000, 2200):
        assert h.send(0xF2)
        h.wait(us)
        h.got.clear()
        assert h.send(0xEE)
        h.bytes(0xEE)


def key_and_command(h):
    """At the same time. The answer comes first, then the key, unless the key was through."""
    for us in range(0, 1300, 123):
        h.key(0x1C)
        h.wait(us)
        assert h.send(0xEE)
        h.bytes(*([0x1C, 0xEE] if h.got[:1] == [0x1C] else [0xEE, 0x1C]))


def slow(h):
    h.command(0xED, 0xFA, hold_us=5000, slow_us=20)
    h.command(1, 0xFA, slow_us=25)


SITUATIONS = [every_place, three_times, busy_computer, once_more, second_byte, all_commands, switched_off, reset_while_keys_wait, gives_up, impatient,
              key_and_command, slow]


@pytest.mark.parametrize("situation", SITUATIONS, ids=lambda f: f.__name__)
def test_keyboard(situation):
    h = Host()
    h.bytes(0xAA)
    situation(h)
