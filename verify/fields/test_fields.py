"""Is every row of the register manual true on the chip? (docs/registers.md, which idea 106 did not cover)"""

import os
import shutil
import tempfile

import check
import pytest
from parse import registers

_cache = {}


def once(name, f):
    if name not in _cache:
        _cache[name] = f()
    return _cache[name]


@pytest.mark.parametrize("name, addr, ok, got, want", once("reset", check.check_reset), ids=lambda x: "")
def test_reset_value(name, addr, ok, got, want):
    assert ok, f"{name} at {addr}: reset reads {got}, the manual says {want}"


@pytest.mark.parametrize("name, addr, ok", once("rw", check.check_rw), ids=lambda x: "")
def test_reads_back_as_written(name, addr, ok):
    assert ok, f"{name} at {addr} does not read back what is written, but the manual calls it rw"


def test_the_identity_is_constant():
    assert check.check_id()


def test_the_timer_counts():
    assert check.check_timer_counts()


def test_a_flag_is_cleared_by_writing_one():
    assert check.check_w1c_irq()


def test_gctrl_starts_and_stops_an_engine():
    assert check.check_gctrl_start_stop()


def test_a_queue_takes_a_word():
    assert check.check_fifo_tx()


def test_every_register_is_checked_or_named():
    assert check.left_over() == []


def _corrupt(sub):
    d = tempfile.mkdtemp()
    shutil.copytree(os.path.join(check.HERE, "../../docs"), os.path.join(d, "docs"))
    p = os.path.join(d, "docs/registers.md")
    text = open(p).read()
    for a, b in sub:
        assert text.count(a) == 1, a
        text = text.replace(a, b)
    open(p, "w").write(text)
    return os.path.join(d, "docs")


def test_a_wrong_reset_is_caught(monkeypatch):
    """Control: the manual says the chip's identity is 0xc400, the chip says 0xc401"""
    monkeypatch.setenv("MANUAL", _corrupt([("| 0x01 | ID | 0xc401 ", "| 0x01 | ID | 0xc400 ")]))
    assert any(not ok for _, _, ok, *_ in check.check_reset())


def test_a_wrong_access_is_caught(monkeypatch):
    """Control: the manual calls the identity rw, but a write does not stick"""
    monkeypatch.setenv("MANUAL", _corrupt([("| 0x01 | ID | 0xc401 | 15:0 | ID | ro |", "| 0x01 | ID | 0xc401 | 15:0 | ID | rw |")]))
    assert registers()  # reads the corrupted copy
    assert any(not ok for *_, ok in check.check_rw())
