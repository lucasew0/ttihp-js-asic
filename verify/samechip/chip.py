"""Is a netlist our chip? Brings the source and a netlist (or a second source) into one form and compares them with same.py.

python samechip/chip.py SRC NETLIST.nl.v     the netlist of a layout, needs PDK_ROOT for the function of each cell
python samechip/chip.py SRC OTHER_SRC        two sources; the second one is synthesised with clock gates first
"""

import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]
from lib.rtl import _run_yosys  # noqa: E402
import lost  # noqa: E402
import same  # noqa: E402

OTHER = {"braavos_store.v": "store.v", "sram_bb.v": "sram.v"}         # these two are described anew, see there
STATES = "S_FETCH = 3'd0, S_FWAIT = 3'd1, S_EXEC = 3'd2, S_MEM = 3'd3, S_MWAIT = 3'd4, S_WAITEV = 3'd5;"
ONE_EACH = "S_FETCH = 6'd1, S_FWAIT = 6'd8, S_EXEC = 6'd4, S_MEM = 6'd32, S_MWAIT = 6'd2, S_WAITEV = 6'd16;"
TOP = "tt_um_lucasew0_braavos"


def verilog(src):
    return sorted(f for f in os.listdir(src) if f.endswith(".v"))


def edit(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def source(src, to, prefix, one_each):
    """The source with its edges written as steps (clk is 1 in a step with a rising edge, 0 in one with a falling edge) and
    its latches as registers, see store.v."""
    out = []
    ours = verilog(src)
    assert set(OTHER) <= set(ours)
    for f in [f for f in ours if f not in OTHER] + ["store.v", "sram.v", "top.v"]:
        text = open(os.path.join(src if f in ours else HERE, f)).read()
        text = text.replace("always @(posedge clk)", "always @($global_clock) if (clk)").replace("always @(negedge clk)", "always @($global_clock) if (!clk)")
        assert "@(posedge" not in text and "@(negedge" not in text, f
        if f == "braavos_byte_engine.v" and one_each:
            # Synthesis gives the six states one register each (its log lists them): same names, other numbers.
            # Only these six are ever written, so nothing else can be there after a reset.
            assert not re.search(r"\bstate\s*<=(?!\s*(S_|bus_we \? S_))", text)
            text = edit(text, STATES, ONE_EACH)
            names = re.findall(r"S_\w+(?= =)", ONE_EACH)
            text = edit(text, "reg [2:0]  state;", "reg [5:0]  state;\n  always @* assume (%s);" % " || ".join("state == " + n for n in names))
        if f == "braavos_crc.v" and "SEARCH" in text:           # the unit without the search never sets this bit
            text = edit(text, "  wire [31:0] crc_next", "  always @* assume (SEARCH != 0 || !cfg[11]);\n  wire [31:0] crc_next")
        out.append(prefix + f)
        open(os.path.join(to, prefix + f), "w").write(text)
    return " ".join(out)


SHAPE = "opt -fast; splitnets; techmap; simplemap; opt -fast; opt_clean; rename top {0}; write_rtlil {0}.il; design -reset; "


def gates(src, tmp, width=4):
    """A quick synthesis with a clock gate for every group of at least `width` registers. Returns how many and what sleeps."""
    d = os.path.join(tmp, "gated")
    os.makedirs(d)
    for f in verilog(src):
        shutil.copy(os.path.join(src, f), d)
    names = " ".join(verilog(src))
    open(os.path.join(d, "bb.v"), "w").write("(* blackbox *) module sg13cmos5l_lgcp_1 (input CLK, GATE, output GCLK); endmodule\n")
    # dfflegalize and the map at the end leave the cells of the library that cells.v describes
    open(os.path.join(d, "map.v"), "w").write(
        "module \\$_DFF_P_ (input C, D, output Q); sg13cmos5l_dfrbpq_1 _TECHMAP_REPLACE_ (.CLK(C), .D(D), .RESET_B(1'b1), .Q(Q)); endmodule\n"
        "module \\$_DLATCH_P_ (input E, D, output Q); sg13cmos5l_dlhq_1 _TECHMAP_REPLACE_ (.GATE(E), .D(D), .Q(Q)); endmodule\n"
        "module \\$_DLATCH_N_ (input E, D, output Q); sg13cmos5l_dllrq_1 _TECHMAP_REPLACE_ (.GATE_N(E), .RESET_B(1'b1), .D(D), .Q(Q)); endmodule\n")
    _run_yosys(f"read_verilog -DSCL_sg13cmos5l_stdcell -sv {names} bb.v; hierarchy -top {TOP}; synth -flatten -nofsm -top {TOP}; opt; "
               f"clockgate -pos sg13cmos5l_lgcp_1 GATE:CLK:GCLK -min_net_size {width}; "
               "dfflegalize -cell $_DFF_P_ x -cell $_DLATCH_P_ x -cell $_DLATCH_N_ x; techmap -map map.v; opt_clean; "
               "write_verilog -noattr net.v; write_json net.json", d)
    cells = json.load(open(os.path.join(d, "net.json")))["modules"][TOP]["cells"].values()
    out = {c["connections"]["GCLK"][0] for c in cells if c["type"].endswith("lgcp_1")}
    regs = [c["connections"]["CLK"][0] in out for c in cells if "dfrbpq" in c["type"]]
    return os.path.join(d, "net.v"), len(out), sum(regs), len(regs)


def compare(src, other, tmp, quiet=False, only=''):
    """other: a source tree, or a netlist of library cells. Returns what same.py found."""
    netlist = other.endswith(".v")
    s = "read_verilog -formal -sv %s; hierarchy -top top; proc; chformal -lower; flatten; memory_map; " % source(src, tmp, "a_", netlist and "u_be.state[3]" in open(other).read())
    s += SHAPE.format("gold")
    if netlist:
        shutil.copy(other, os.path.join(tmp, "net.v"))
        for f in ("cells.v", "sram.v", "top.v"):
            shutil.copy(os.path.join(HERE, f), tmp)
        s += "read_verilog -sv cells.v sram.v; "
        if os.environ.get("PDK_ROOT"):
            lib = os.path.join(os.environ["PDK_ROOT"], "ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib")
            shutil.copy(lib, os.path.join(tmp, "cells.lib"))
            s += "read_liberty -nooverwrite -ignore_miss_func cells.lib; "
        s += "read_verilog net.v top.v; hierarchy -top top; proc; flatten; "
    else:
        s += "read_verilog -formal -sv %s; hierarchy -top top; proc; chformal -lower; flatten; memory_map; " % source(other, tmp, "b_", False)
    s += SHAPE.format("gate") + "read_rtlil gold.il; read_rtlil gate.il; write_json both.json"
    _run_yosys(s, tmp)
    both = json.load(open(os.path.join(tmp, "both.json")))["modules"]
    named = lost.name(both) if netlist else 0
    if named and not quiet:
        print(f"{named} registers without a name, named by what a load writes into them")
    return same.compare(both, quiet, only)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as t:
        what = sys.argv[2]
        if os.path.isdir(what):
            what, n, asleep, regs = gates(what, t)
            print(f"{n} clock gates, {asleep} of {regs} registers behind one")
        r = compare(sys.argv[1], what, t)
    sys.exit(3 if r["differ"] else 0)      # 3: it differs. Any other number but 0: nothing was compared
