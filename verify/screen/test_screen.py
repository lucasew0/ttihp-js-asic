"""Any old monitor shows what an unknown device says"""

import random

import monitor
import numpy as np
import pytest
from monitor import Complaint, png, read, shapes
from screen import FIGURES, SYNC, font, wide
from show import play, trial


@pytest.mark.parametrize("i", range(7))
def test_every_picture_shows_the_last_messages(i):
    p, wrong, seen = trial("calm", "test", i)
    assert not wrong and seen > 2, (p.name, p.family, wrong)


@pytest.mark.parametrize("i", range(3))
def test_a_device_that_never_stops(i):
    p, wrong, seen = trial("torrent", "test", i, pictures=5)
    assert not wrong and seen > 3, (p.name, p.family, wrong)


@pytest.mark.parametrize("kind", ["pulled", "rubbish"])
@pytest.mark.parametrize("i", [3, 4])
def test_accidents(kind, i):
    p, wrong, _ = trial(kind, "test", i)
    assert not wrong, (p.name, p.family, wrong)


MISTAKES = {
    "lines too long": ("calm", dict(sync=SYNC.replace("nop  [4]\n.wrap", "nop  [5]\n.wrap"))),             # 0.8 %
    "510 lines": ("calm", dict(change=[("        cmpi r2, 35\n", "        cmpi r2, 34\n")])),
    "writes where it draws": ("torrent", dict(change=[("        st   r2, [r0+FILL]\n        st   r2, [r0+WP]\n",
                                                       "        ld   r2, [r0+PLACES]\n        st   r2, [r0+WP]\n")])),
    "wrong figures": ("calm", dict(change=[("        shri r1, 8\n        andi r1, 15\n", "        shri r1, 8\n        andi r1, 7\n")]))}


@pytest.mark.parametrize("name", MISTAKES)
def test_mistakes_are_noticed(name):
    kind, how = MISTAKES[name]
    assert any(trial(kind, "test", i, pictures=5, **how)[1] for i in (0, 1))


def drawn(text, inverted=False, count=2):
    """A picture as a monitor would see it, from nothing but the shapes"""
    known, w = shapes(FIGURES), wide(count) / 60e6 * 25.175e6
    out = np.zeros((480, 640), np.uint8)
    for y in range(480):
        for x in range(640):
            gy, gx = (y - 126 - 4) // 4, int((x - (640 - 32 * count * w) / 2) // w)
            if not 0 <= gy < 8 or not 0 <= gx < 32 * count:
                continue
            f, fx = divmod(gx % 32 - 2, 7)
            on = 0 <= f < 4 and fx < 5 and gy < 7 and known[int(text[gx // 32 * 4 + f], 16)][gy, fx]
            out[y, x] = 0x77 * (bool(on) ^ inverted)
    return out


def test_the_reader(tmp_path):
    r = random.Random(1)
    for inverted in (False, True):
        text = "".join(r.choice("0123456789ABCDEF") for _ in range(8))
        q = drawn(text, inverted)
        assert read(q, FIGURES, 2, wide(2)) == [(inverted, text)]
        q[150:154, 200:206] ^= 0x77
        with pytest.raises(Complaint):
            read(q, FIGURES, 2, wide(2))
    png(q, tmp_path / "x.png")
    assert (tmp_path / "x.png").read_bytes()[:4] == b"\x89PNG"


def test_no_two_figures_look_the_same():
    f = font()
    assert len({tuple(f[16 * k + n] for k in range(8)) for n in range(16)}) == 16


def test_the_monitor_wants_the_standard():
    changes = [(0, 0)]
    with pytest.raises(Complaint):
        monitor.pictures(changes)
    *_, pictures, at, _ = play("calm", "test", 0, pictures=2)
    assert len(pictures) >= 2 and pictures[0].shape == (480, 640)
