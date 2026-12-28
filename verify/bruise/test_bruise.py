"""One stored bit of a working chip turns over: see study.py"""

import json
import os
import re
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cable_run  # noqa: E402
import crowd_run  # noqa: E402
import flip  # noqa: E402
import design  # noqa: E402
import study  # noqa: E402
from lib.board import Board, R  # noqa: E402
from nurse import Nurse  # noqa: E402

ENGINE = "g_eng[0].u_eng."


@pytest.fixture(scope="module")
def cable():
    return cable_run.Bench()


@pytest.fixture(scope="module")
def crowd():
    return crowd_run.Bench()


def helper():
    return Nurse(cable_run.fixed(), look=cable_run.look)


def test_the_needle_turns_one_bit():
    b = Board(flip.files(), flip.TOP, uio_in=0xFF, ena=1, put=0)
    places = {"sram.mem[300]": 300, "sram.mem[511]": 511, "g_store[2].u_store.g_word[31].word": 0x4000 + 95, ENGINE + "cfg_div_int": R.eng(0, R.E_DIV_INT),
              "g_eng[3].u_eng.cfg_lane": R.eng(3, R.E_LANECFG), "pinsel[13]": R.glob(R.G_PINSEL) + 13, "u_crc1.init": 0x80A3}
    before = {a: b.read(a) for a in places.values()}
    for bit, (name, a) in enumerate(places.items()):
        bit = min(bit, 4)
        flip.prick(b.sim, name, bit, b.clock)
        assert {x: b.read(x) for x in before} == {**before, a: before[a] ^ 1 << bit}
        b.write(a, before[a])


def test_nothing_forgotten(tmp_path, monkeypatch):
    """Every register that the synthesis tool makes has its place"""
    bits = {g: sum(w for n, w in flip.SPOTS if study.group(n) == g) for g in ("SRAM", "programs of the bit-engines", "registers")}
    assert bits == {"SRAM": 8192, "programs of the bit-engines": 2048, "registers": 2965}
    yosys = pytest.importorskip("yowasp_yosys")
    monkeypatch.chdir(tmp_path)
    files = [shutil.copy(f, tmp_path) for f in design.CHIP if "sram_fast" not in f] + [shutil.copy(os.path.join(design.SRC, "sram_bb.v"), tmp_path)]
    files = [os.path.basename(f) for f in files]            # the tool runs in a box that does not see every directory
    yosys.run_yosys(["-q", "-p", f"read_verilog -sv {' '.join(files)}; hierarchy -top {design.TOP}; proc; memory -nomap; flatten; memory_map; opt_clean; write_json ff.json"])
    net = json.load(open("ff.json"))["modules"][design.TOP]
    names, mine = {}, {re.sub(r"\[\d+\]$", "", n) for n, _ in flip.SPOTS}
    for n, v in net["netnames"].items():
        for b in v["bits"]:
            names.setdefault(b, set()).add(re.sub(r"\[\d+\]$", "", n))
    made = [names[b] for c in net["cells"].values() if c["type"] == "$dff" for b in c["connections"]["Q"]]
    # the read ports of the byte-engine's registers are the tool's own arrangement
    assert len(made) > 2900 and all(n & mine or all("rdreg" in x for x in n) for n in made)


def test_nurse_does_not_disturb(cable, crowd):
    n = helper()
    assert cable.trial("sram.mem[0]", 0, 0, n)[0] == "right" and n.done
    assert crowd.trial(None, nurse=True)[0] == "right" and crowd.rounds > 1


def test_a_stuck_engine():
    """An engine that never finishes its message stopped all four wires, until there was a time limit"""
    job = ENGINE + "cfg_shift", 3, 1000
    assert cable_run.Bench(change=study.BEFORE).trial(*job, clocks=300_000, longer=600_000)[0] == "dead"
    assert cable_run.Bench().trial(*job, clocks=300_000, longer=600_000)[0] == "right"


@pytest.mark.parametrize("spot,bit", [("u_be.halted", 0), ("u_be.state", 2), (ENGINE + "cfg_div_int", 10), ("g_eng[2].u_eng.pc", 3)])
def test_registers_with_a_nurse(cable, spot, bit):
    assert cable.trial(spot, bit, 1500, helper())[0] in ("right", "healed")


def test_the_program_itself(crowd):
    """A bit of CROWD's program: wrong for good alone, healed with the nurse"""
    assert crowd.trial("sram.mem[20]", 3, 3000)[0] in ("wrong", "dead")
    assert crowd.trial("sram.mem[20]", 3, 3000, nurse=True)[0] in ("right", "healed")
