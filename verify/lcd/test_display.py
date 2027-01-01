"""Idea 125 as the display's data sheet wants it: display.py in front of strict.py. The long run is study.py, the planted mistakes plants.py."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import panel                                                    # noqa: E402
import plants                                                   # noqa: E402
import study                                                    # noqa: E402
from expect import glass                                        # noqa: E402
from strict import Display                                      # noqa: E402
from test_lcd import NIBBLES                                    # noqa: E402


@pytest.mark.parametrize("baud", [9600, 115200])
@pytest.mark.parametrize("text", ["Hello, Braavos!\nT=23.5 C", "sixteen letters!\n\none more", "a longer line goes on below\r\nand then", plants.TEXT[-303:]])
def test_what_a_device_says_stands_on_the_glass(text, baud):
    got, wrong = study.read(text, baud)
    assert (got, wrong) == (glass(text), [])


def test_a_device_that_speaks_before_the_display_is_awake():
    """Its first letters wait in the chip's memory"""
    got, wrong = study.read("awake at once\n" * 4 + "yes", 9600, at=3000)
    assert (got, wrong) == (glass("awake at once\n" * 4 + "yes"), [])


@pytest.mark.parametrize("name", plants.PLANTS)
def test_a_planted_mistake_is_noticed(name):
    _, right, wrong = plants.one(name)
    assert not right or wrong


def test_the_first_program_needs_a_display_that_is_never_busy():
    """panel.py gives the pins the right levels in the right order, but no pauses, and does not switch the display on"""
    d = Display()
    for n, w in enumerate(panel.run(NIBBLES)):
        d.wires(40e6 + 1000 + n * 50 / 3, w >> panel.RS_PIN & 1, w >> panel.E_PIN & 1, w & 15)
    assert d.glass() is None
    assert any("busy" in what or "start-up" in what for _, what in d.wrong)
