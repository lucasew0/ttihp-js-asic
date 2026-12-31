"""Tiny circuits for same.py itself: what it must not call the same (the first four are from Codex's report 0063)."""
import same

R = {"type": "$_FF_", "connections": {"Q": [3], "D": [2]}}


def ff(q, d):
    return {"type": "$_FF_", "connections": {"Q": [q], "D": [d]}}


def cell(kind, a, b, y):
    return {"type": kind, "connections": {"A": [a], "B": [b], "Y": [y]}}


def chip(out, registers, cells):
    pins = {"clk": ("input", 7), "r": ("input", 2), "i": ("input", 9), "o": ("output", out)}
    return {"ports": {n: {"direction": d, "bits": [b]} for n, (d, b) in pins.items()},
            "netnames": {n: {"bits": [b]} for n, b in {"u.rst": 3, **registers}.items()}, "cells": dict(enumerate([R, *cells]))}


X_XOR_Y = [ff(4, 4), ff(5, 5), cell("$_XOR_", 4, 5, 6)]


def differ(gold, gate):
    return same.compare({"gold": gold, "gate": gate}, quiet=True)["differ"]


def test_a_register_that_nobody_reads_may_be_missing():
    assert not differ(chip(3, {"x": 4}, [ff(4, 4)]), chip(3, {}, []))
    assert not differ(chip(3, {}, []), chip(3, {"y": 4}, [ff(4, 4)]))


def test_a_missing_register_that_matters_is_found():
    assert differ(chip(6, {"x": 4, "y": 5}, X_XOR_Y), chip("0", {"x": 4}, [ff(4, 4)])) == ["o[0]"]


def test_two_registers_in_one_that_never_become_equal():
    """Each keeps its value for ever, so no step tears them apart: only the question how they begin finds it."""
    assert any("a reset leaves them apart" in d for d in differ(chip(6, {"x": 4, "y": 5}, X_XOR_Y), chip("0", {"x": 4, "y": 4}, [ff(4, 4)])))


def test_two_registers_in_one_that_are_equal_after_a_reset():
    both = [cell("$_ANDNOT_", 9, 3, 8), ff(4, 8)]
    assert not differ(chip(6, {"x": 4, "y": 5}, [*both, ff(5, 8), cell("$_XOR_", 4, 5, 6)]), chip("0", {"x": 4, "y": 4}, both))


def test_a_pin_that_only_one_side_has():
    more = chip(3, {}, [])
    more["ports"]["p"] = {"direction": "output", "bits": ["0"]}
    assert differ(chip(3, {}, []), more) and differ(chip(3, {}, []), more) == ["pin p[0] is only on one side"]
