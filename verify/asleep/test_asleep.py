"""Clocks only where something changes: is it still the same chip on every clock, and would we notice if not?"""

import json
import os
import re
import shutil

import pytest

import chip

HERE = os.path.dirname(os.path.abspath(__file__))
OURS = os.path.join(HERE, "../../src")


def test_the_same_chip_with_nine_of_ten_registers_asleep(asleep, tmp_path):
    """The patched source, synthesised with clock gates, against our unchanged source: every register and every pin gets
    the same next value, whatever the registers hold and the pins see."""
    net, gates, sleeping, regs = chip.gates(asleep, str(tmp_path))
    assert gates > 300 and sleeping > 0.88 * regs
    r = chip.compare(OURS, net, str(tmp_path))
    assert r["differ"] == []        # registers that only the netlist has may hold anything and still nothing differs
    assert r["compared"] > 5000 and r["compared"] - r["by_shape"] > 3000
    assert {re.sub(r"\[\d+\]$", "", n) for n in r["only_first"]} <= {"u.u_be.r[0]", "u.u_crc0.cfg"}      # r0 is always 0, unit 0 has no search
    assert r["assumed"] <= 3


# each one leaves out a reason to wake up
FORGOT = {
    "a write to FLAGS": ("braavos_bit_engine.v", "csr_addr == 5'd0 || csr_addr == 5'd14 ||", "csr_addr == 5'd0 ||", "g_eng.*(err|coll|irq_f|doorbell)$"),
    "a stop from outside": ("braavos_bit_engine.v", "issue || g_start || g_stop\n", "issue || g_start\n", "eng_run"),
    "the reset of the shift registers": ("braavos_bit_engine.v", "if (rst || issue) begin\n    x_reg", "if (issue) begin\n    x_reg", "g_eng.*x_reg"),
    "the divider that is not at rest": ("braavos_bit_engine.v", " || frac_acc != 8'd0)", ")", "g_eng.*frac_acc"),
    "a byte for the checksum": ("braavos_crc.v", "tap_v || feed_go || search || csr_we) begin", "tap_v || search || csr_we) begin", "u_crc..feed_cnt"),
    "the end of a request of the host": ("braavos_host_spi.v", "rst || bus_req || (csn", "rst || (csn", "h_req$"),
    "an event for the byte-engine": ("braavos_byte_engine.v", "(events & i8) != 8'd0);\n  always", "(events & i8) == 8'hFF);\n  always", "u_be.state"),
}


@pytest.mark.parametrize("what", FORGOT)
def test_a_forgotten_reason_to_wake_up_is_found(what, asleep, tmp_path):
    f, old, new, where = FORGOT[what]
    src = shutil.copytree(asleep, tmp_path / "src")
    text = (src / f).read_text()
    assert text.count(old) == 1
    (src / f).write_text(text.replace(old, new))
    r = chip.compare(OURS, str(src), str(tmp_path), only=where)
    assert r["compared"] and r["differ"], "nobody noticed"


def test_the_settings_ask_for_the_gate_we_already_use(asleep):
    s = json.load(open(os.path.join(asleep, "config.json")))
    assert s["SYNTH_CLOCKGATE_MIN_WIDTH"] == 4 and s["SYNTH_CLOCKGATE_POSEDGE_ICG"] == "sg13cmos5l_lgcp_1/GATE/CLK/GCLK"
    assert "sg13cmos5l_lgcp_1 cg (.CLK(clk), .GATE(en), .GCLK(gclk));" in open(os.path.join(asleep, "braavos_store.v")).read()


@pytest.mark.skipif("LAYOUT" not in os.environ or "PDK_ROOT" not in os.environ, reason="needs LAYOUT=netlist of a layout and PDK_ROOT")
def test_a_layout_is_our_chip(tmp_path):
    r = chip.compare(OURS, os.path.abspath(os.environ["LAYOUT"]), str(tmp_path))
    assert r["differ"] == [] and r["compared"] > 5000
