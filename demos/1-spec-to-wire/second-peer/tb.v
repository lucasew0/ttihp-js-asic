// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/1ps
module tb;
  wire a, b;
  tri1 line;
  assign line = a ? 1'b0 : 1'bz;
  assign line = b ? 1'b0 : 1'bz;
  judge  #(.ADDR(4'h5)) j (.line(line), .pull(a));
  device #(.ADDR(4'h5)) d (.line(line), .pull(b));
  initial if ($test$plusargs("EDGES")) forever @(line) $display("E %0.3f %b", $realtime, line);
endmodule
