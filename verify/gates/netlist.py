"""Make a finished-gates netlist run in Verilator, with a random state at power-up.

    python -m gates.netlist NETLIST.v CELLS.v OUT_DIR

The combinational cells are IHP's own. Flops, latches and clock gates are IHP's functions written without
UDPs, which Verilator lacks. Control flops start at a random value (the simulator picks it from a seed).
Storage that nothing resets (FIFO words, program stores) starts at 0 as in the golden model, because the
model could not know what a program that reads unwritten storage should see."""

import os
import re
import sys

STORAGE = re.compile(r"mem[0-3]\[\d+\]|\.word\[\d+\]")
DUMB = re.compile(r"^ *sg13cmos5l_(?:fill|decap|antennanp)\w* .*?;\n", re.M | re.S)

MINE = """
module gates_top (
    input wire [7:0] ui_in, output wire [7:0] uo_out, input wire [7:0] uio_in, output wire [7:0] uio_out,
    output wire [7:0] uio_oe, input wire ena, input wire clk, input wire rst_n);
  tt_um_lucasew0_braavos chip (.ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out),
                               .uio_oe(uio_oe), .ena(ena), .clk(clk), .rst_n(rst_n));
  // Control flops that start at random can write a word of storage before the reset reaches them. In silicon that
  // storage starts at random anyway; the golden model starts it at 0, so here nothing is stored in the first clocks.
  reg [2:0] age;
  initial age = 3'd0;
  `ifdef RANDOM_MEM
  wire warm = 1'b1;     // storage starts at random and takes whatever comes, like silicon
  `else
  wire warm = age[2];
  `endif
  always @(posedge clk) if (!warm) age <= age + 3'd1;
endmodule
module ihp_mux2 (output z, input a, b, s);
  assign z = s ? b : a;
endmodule
module ihp_mux4 (output z, input a, b, c, d, s0, s1);
  assign z = s1 ? (s0 ? d : c) : (s0 ? b : a);
endmodule
module gate_dff (output reg Q, input CLK, D, RESET_B);
  always @(posedge CLK or negedge RESET_B) if (!RESET_B) Q <= 1'b0; else Q <= D;
endmodule
module gate_dff_storage (output reg Q, input CLK, D, RESET_B);
  `ifndef RANDOM_MEM
  initial Q = 1'b0;
  `endif
  always @(posedge CLK or negedge RESET_B) if (!RESET_B) Q <= 1'b0; else if (gates_top.warm) Q <= D;
endmodule
module gate_latch_storage (output reg Q, input D, GATE);
  `ifndef RANDOM_MEM
  initial Q = 1'b0;
  `endif
  always_latch if (GATE) Q = D;
endmodule
module gate_latch_low (output reg Q, input D, GATE_N, RESET_B);
  always_latch if (!RESET_B) Q = 1'b0; else if (!GATE_N) Q = D;
endmodule
module gate_clock (output GCLK, input CLK, GATE);
  reg en;
  always_latch if (!CLK) en = GATE & gates_top.warm;    // only the program stores have clock gates
  assign GCLK = CLK & en;
endmodule
"""


def convert(netlist, cells, out):
    text = DUMB.sub("", open(netlist).read())
    count = {}

    def flop(m):
        q = re.search(r"\.Q\((.*?)\)\s*[,)]", m.group(0), re.S).group(1)
        kind = "gate_dff_storage" if STORAGE.search(q) else "gate_dff"
        count[kind] = count.get(kind, 0) + 1
        return f" {kind} " + m.group(1)

    text = re.sub(r"^ *sg13cmos5l_dfrbpq_\d (.*?;\n)", flop, text, flags=re.M | re.S)
    for cell, mine in (("dlhq", "gate_latch_storage"), ("dllrq", "gate_latch_low"), ("lgcp", "gate_clock")):
        text, count[mine] = re.subn(rf"^ *sg13cmos5l_{cell}_\d ", f" {mine} ", text, flags=re.M)
    # Nor does a stray access before the reset reach the SRAM
    text, count["sram"] = re.subn(r"\.A_MEN\((\w+)\)", r".A_MEN(\1 & gates_top.warm)", text)
    used = set(re.findall(r"^ *(sg13cmos5l_\w+) ", text, re.M))
    lib = open(cells).read()
    body = "`timescale 1ns/1ps\n"
    for c in sorted(used):
        m = re.search(rf"^module {c}\b.*?^endmodule", lib, re.M | re.S)
        cell = re.sub(r"\bspecify\b.*?\bendspecify\b", "", m.group(0), flags=re.S)
        assert not re.search(r"ihp_(?!mux)|delayed_", cell), c
        body += re.sub(r"\b(ihp_mux[24]) \(", r"\1 u (", cell) + "\n"
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "netlist.v"), "w").write(text)
    open(os.path.join(out, "cells.v"), "w").write(body + MINE)
    return count


if __name__ == "__main__":
    print(convert(*sys.argv[1:4]))
