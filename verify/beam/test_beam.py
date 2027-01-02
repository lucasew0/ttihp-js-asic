"""An oscilloscope with a monitor and no computer: is on the screen what is on the wire?"""

import numpy as np
import pytest

from beam import MAP, MARK, ROW_WORDS, STEPS, image  # isort: skip  (first: it sets the paths)
import monitor
from eye import DASH, POINTS, ROWS, Seen, points
from monitor import Complaint
from show import press, sweep, trial, visit
from slack import LOOPS, WANTED, longest


def test_size():
    assert len(image()[0]) <= MAP and MAP + ROW_WORDS * (STEPS + 1) == 512


def test_the_picture_is_never_late():
    code, names = image()
    assert longest(code, names)[0] < 0.7 * WANTED


def test_the_calculator_sees_a_long_way():
    """control: the curve's points are worked out without a look at the queue, and more of them"""
    code, names = image(change=[("part:   jal  r6, feed\n", "part:   nop\n")])
    assert longest(code, names, LOOPS | dict(part=4))[0] > longest(*image())[0] + 400


@pytest.mark.parametrize("i", range(7))
def test_named_right(i):
    kind, word, _, ideal, x, wrong = trial("test", i)
    assert not wrong and x["word"] == word, (kind, wrong, x)
    if ideal:
        assert abs(x["low"] - ideal["low"]) < 0.1 and (kind.startswith("pull-up") or abs(x["high"] - ideal["high"]) < 0.1)


def test_a_wrong_mark_is_not_taken():
    """The button was pressed while the probe was at a device of a lower voltage: no lines at all are better than wrong ones"""
    *_, b = visit("test", 4, probe=0)
    assert b.read(b.names["HIGH"]) == b.read(b.names["LOW"]) == 0
    sweep(b)
    with pytest.raises(Complaint, match="no dashed lines"):
        Seen(monitor.pictures(b.film(55))[-1])
    b.probe = 1
    press(b, MARK, 150)
    assert 28 <= b.read(b.names["LOW"]) - b.read(b.names["HIGH"]) <= 38


@pytest.mark.parametrize("limit, hyst", [(0.42, 0.06), (0.58, 0.06), (0.35, 0.03), (0.65, 0.03)])
def test_pins_at_the_limits(limit, hyst):
    """Wherever the pin changes: the right lines, or none if a part of the picture is cut off. (With 0.58 the first version went too far and changed its
    time base by itself)"""
    *_, ideal, b = visit("test", 1, limit=(limit, hyst))
    a, z = b.read(b.names["HIGH"]), b.read(b.names["LOW"])
    assert b.read(b.names["OFFSET"]) <= 58 and b.read(b.names["WHICH"]) == 2 and (28 <= z - a <= 38 or a == z == 0 and not 0.4 < limit < 0.6)
    for _ in range(3):
        sweep(b)
    assert b.read(b.names["WHICH"]) == 2
    if a:
        s = Seen(monitor.pictures(b.film(55))[-1])
        assert s.lines == (a, z) and abs(np.nanmax(s.high) - ideal["high"]) < 0.08 and abs(np.nanmin(s.low) - ideal["low"]) < 0.08


def rest_of_the_last_picture(change=()):
    """What a picture finds in the four words PAST at its first step: it has to be nothing, or the first step has holes when the curve is cut off at the top"""
    *_, b = visit("test", 1, limit=(0.5, 0.05), change=change)
    b.write(b.names["OFFSET"], [75])
    for _ in range(3):
        sweep(b)
    while (b.read(b.names["PLACE"]) - MAP) // ROW_WORDS < 5:
        b.clock(3000)
    return [b.read(MAP + k) for k in range(ROW_WORDS)]


def test_a_picture_starts_afresh():
    assert rest_of_the_last_picture()[2:] == [0xFFFF, 0xFFFF]
    # control: without the clearing (up to idea 138 it went to an address where nothing is, 0xFFE0, because 32 doesn't fit in an offset)
    assert rest_of_the_last_picture([("        st   r0, [r1]\n        st   r0, [r1+1]\n        st   r0, [r1+2]\n        st   r0, [r1+3]\n", "")])[2:] == [0x1111, 0x1111]

def test_without_time_for_the_slow_voltage():
    """control"""
    *_, ideal, x, wrong = trial("r91", 2, settle=60)
    assert wrong or abs(x["high"] - ideal["high"]) > 0.1 or abs(x["low"] - ideal["low"]) > 0.1


def drawn(cells):
    out = np.zeros((480, 640), np.uint8)
    w = 22 / 60e6 * 25.175e6
    for x in range(640):
        c = int((x + 0.5 - (640 - POINTS * w) / 2) // w)
        if 0 <= c < POINTS:
            out[24:456, x] = np.repeat(cells[:, c], 9) * 0x77
    return out


def test_the_reader():
    cells = np.zeros((ROWS, POINTS), bool)
    cells[8, DASH] = cells[39, DASH] = True
    cells[15:32, 20] = cells[15, 20:] = cells[31, :21] = True
    cells[-1, 3:5] = True
    q = drawn(cells)
    assert (points(q)[0] == cells).all()
    s = Seen(q)
    assert s.base == 0 and s.lines == (8, 39) and abs(s.high[40] - 0.79) < 0.02 and abs(s.low[5] - 0.24) < 0.02
    for bad in ((slice(100, 103), slice(298, 303)), (slice(20, 30), slice(100, 105))):
        p = q.copy()
        p[bad] ^= 0x77
        with pytest.raises(Complaint):
            points(p)
