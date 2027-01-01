"""The Verilog of the delay itself, with a cell of the library that takes its time, in a simulator that knows time (iverilog): does line.py say the same?"""

import os
import re
import subprocess
import tempfile

import conftest  # noqa: F401
from line import corner

CELLS = """
`timescale 1ns/1fs
module sg13cmos5l_dlygate4sd3_1 (input A, output reg X);
  always @(A) X <= #(A ? {up} : {down}) A;
endmodule
module sg13cmos5l_mux2_1 (input A0, input A1, input S, output reg X);
  wire x = S ? A1 : A0;
  always @(x) X <= #(x ? {gup} : {gdown}) x;
endmodule
module bench;
  reg on = 0, ring = 0, pin = 0; reg [5:0] steps = 0; wire late;
  braavos_delay d (.on(on), .ring(ring), .steps(steps), .pin(pin), .late(late));
  integer i; realtime t, u, v;
  initial begin
    on = 1; #200;
    for (i = 0; i < 64; i = i + 1) begin
      steps = i; #200;
      pin = 1; t = $realtime; @(posedge late); u = $realtime - t; #200;
      pin = 0; t = $realtime; @(negedge late); v = $realtime - t; #200;
      ring = 1; #500; @(posedge late); t = $realtime; repeat (8) @(posedge late);
      $display("%0d %0f %0f %0f", i, u, v, ($realtime - t) / 8);
      ring = 0; #200;
    end
    on = 0; #200; if (late !== 0) $display("not quiet");
    $finish;
  end
endmodule
"""


def measured(k):
    """[(ns later of a rising edge, of a falling one, of one swing)] of 64 settings"""
    (up, down), (gup, gdown) = corner(k)
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "bench.v"), "w").write(CELLS.format(up=up, down=down, gup=gup, gdown=gdown))
        subprocess.run(["iverilog", "-g2012", "-DSCL_sg13cmos5l_stdcell", "-s", "bench", "-o", "sim", "bench.v", os.path.join(os.environ["FINE_TREE"], "src/braavos_delay.v")], cwd=d, check=True)
        out = subprocess.run(["vvp", "sim"], cwd=d, check=True, capture_output=True, text=True).stdout
    assert "not" not in out
    return [tuple(map(float, x)) for x in re.findall(r"^\d+ (\S+) (\S+) (\S+)$", out, re.M)]
