"""Is a netlist the chip of a source? On a quick synthesis of ours, and with LAYOUT=NETLIST.nl.v on a real one."""

import os
import re

import pytest

import chip
import plant

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("VERIFY_SRC") or os.path.join(HERE, "../../src")


@pytest.fixture(scope="module")
def netlist(tmp_path_factory):
    d = tmp_path_factory.mktemp("synthesis")
    return open(chip.gates(SRC, str(d), 10**6)[0]).read()          # no clock gates but those of the program stores


def compare(text, tmp, **k):
    (tmp / "in").mkdir()
    (tmp / "in/net.v").write_text(text)
    return chip.compare(SRC, str(tmp / "in/net.v"), str(tmp), **k)


def test_the_netlist_is_our_chip(netlist, tmp_path):
    r = compare(netlist, tmp_path)
    assert r["differ"] == [] and r["compared"] > 5000 and r["compared"] - r["by_shape"] > 2000 and r["assumed"] <= 3


@pytest.mark.parametrize("seed", [2, 7])
def test_two_registers_with_each_others_input_are_found(netlist, tmp_path, seed):
    broken, what = plant.plant(netlist, seed)
    assert what.startswith("two registers")
    r = compare(broken, tmp_path, quiet=True)
    assert r["differ"] and len(r["differ"]) <= 4


def forget(text):
    """The netlist without the names of r1 to r7, as synthesis leaves it when registers sleep"""
    text, n = re.subn(r"^ *wire \[15:0\] \\u_be\.r\[([1-7])\] ;\n", lambda m: "".join(f"  wire lost_{m[1]}_{i}_;\n" for i in range(16)), text, flags=re.M)
    assert n == 7
    return re.sub(r"\\u_be\.r\[([1-7])\] \[(\d+)\]", r"lost_\1_\2_", text)


@pytest.mark.parametrize("swap", [False, True])
def test_registers_without_a_name_are_recognised(netlist, tmp_path, swap):
    text = forget(netlist)
    if swap:                                                        # two bits of r3 get what the other should get
        a, b = sorted((re.search(r"\.D\(([^()]*)\),\n *\.Q\(lost_3_%d_\)" % i, text) for i in (4, 5)), key=lambda m: m.start())
        text = text[:a.start(1)] + b[1] + text[a.end(1):b.start(1)] + a[1] + text[b.end(1):]
    r = compare(text, tmp_path)
    assert bool(r["differ"]) == swap and r["compared"] > 5000


@pytest.mark.skipif("LAYOUT" not in os.environ or "PDK_ROOT" not in os.environ, reason="needs LAYOUT=netlist of a layout and PDK_ROOT")
def test_a_layout_is_our_chip(tmp_path):
    r = chip.compare(SRC, os.path.abspath(os.environ["LAYOUT"]), str(tmp_path))
    assert r["differ"] == [] and r["compared"] > 5000
