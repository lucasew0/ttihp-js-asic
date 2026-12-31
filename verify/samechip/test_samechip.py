"""Is a netlist the chip of a source? On a quick synthesis of ours, and with LAYOUT=NETLIST.nl.v on a real one."""

import os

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


@pytest.mark.skipif("LAYOUT" not in os.environ or "PDK_ROOT" not in os.environ, reason="needs LAYOUT=netlist of a layout and PDK_ROOT")
def test_a_layout_is_our_chip(tmp_path):
    r = chip.compare(SRC, os.path.abspath(os.environ["LAYOUT"]), str(tmp_path))
    assert r["differ"] == [] and r["compared"] > 5000
