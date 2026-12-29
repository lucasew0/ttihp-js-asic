import json
import os
import random
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

from screen import Held, Room, squares  # noqa: E402  (first: it sets the paths)
import lamp  # noqa: E402
import devices  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402
from plug import talk  # noqa: E402
from teach import assemble  # noqa: E402


def test_it_fits():
    assert len(assemble(lamp.EYE).words) <= 32 and len(assemble(lamp.EAR).words) <= 32


def test_one_square_changes_with_every_bit():
    r, state = random.Random(1), (1, 1)
    words = [r.getrandbits(16) for _ in range(30)]
    shown = squares(words, state)
    for i, s in enumerate(shown):
        assert (s[0] ^ state[0]) + (s[1] ^ state[1]) == 1 and s[0] == words[i // 16] >> 15 - i % 16 & 1
        state = s
    assert state[0] == state[1]


@pytest.mark.parametrize("i", range(16))
def test_a_device_nobody_knows(i):
    """Learned from the screen, and then as good as if a host had loaded it"""
    _, shows, right, of, _, host = devices.one(("test", i, {}))
    assert shows is None or shows and right == host


def test_control_without_light():
    assert devices.one(("test", 0, dict(white=0.1)))[1:3] == (0, 0)


def test_with_the_lock_of_69():
    """The page of a maker that the chip knows, and somebody else's"""
    assert devices.one(("lock", 1, dict(signed=1, white=20)))[1:4] == (1, 3, 3)
    assert devices.one(("lock", 1, dict(signed=2, white=20)))[1:3] == (0, 0)


def held(i, **known):
    p = Protocol("again", i)
    return Held(Room(i, **known)), p, Lesson(p)


def test_a_bit_that_is_wrong():
    """One square seen wrongly, one bit missing, one too many: the lesson is refused, and the next good one is taken"""
    b, p, lesson = held(1, shades=(1,), lost=0)
    b.teach(lesson.words, p.rest)
    assert b.learned() == 1
    whole = squares(lesson.words, b.shown)
    for change in (lambda w: w[:77] + w[79:], lambda w: w[:77] + [w[75], w[76]] + w[77:], lambda w: w[:-2]):
        for way in (0, 1):
            plan, end = b.room.show(change(whole) if way else change(whole[2:]))
            b.watch_screen([(1000 + t, s) for t, s in plan], 1060 + end)
            assert b.learned() == 1
    words = list(lesson.words)
    words[5] ^= 0x10
    b.teach(words, p.rest)
    assert b.learned() == 1
    b.teach(lesson.words, p.rest)
    assert b.learned() == 2
    b.allowed = 0xE
    b.heard()
    assert talk(b, p, lesson, random.Random(1)) is None


def test_the_page_may_stumble():
    """Pictures left out only make it longer"""
    assert devices.one(("test", 3, dict(lost=0.3, white=25, pictures=4)))[1] == 1


@pytest.mark.skipif(not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode != 0, reason="no browser")
@pytest.mark.parametrize("i,showings", [(2, 1), (4, 2)])
def test_the_page_in_a_browser(i, showings):
    """What lamp.html really shows, picture by picture; the second time only the darker showing is bright enough not to blind the diodes"""
    b, p, lesson = held(i, white=[None, 20, 150][showings], beside=0.05)
    out = subprocess.run(["node", os.path.join(HERE, "browser.js"), " ".join(f"{w:04x}" for w in lesson.words), "50", str(showings)], capture_output=True, text=True, timeout=100)
    seen = json.loads(out.stdout)
    assert not seen["wrong"] and b.teach_recorded(p.rest, seen["seen"], seen["end"]) >= 1
    b.allowed = 0xE
    b.heard()
    assert talk(b, p, lesson, random.Random(1)) is None
