`default_nettype none
`timescale 1ns / 1ps

/* Testbench for BRAAVOS. The bidirectional pins are modelled as pulled-up wires:
   a pin reads 0 when the chip drives 0 or when the test pulls it low (uio_ext_low). */
module tb ();

  initial begin
    $dumpfile("tb.fst");
    $dumpvars(0, tb);
    #1;
  end

  reg clk;
  reg rst_n;
  reg ena;
  reg  [7:0] ui_in;
  reg  [7:0] uio_ext_low;
  wire [7:0] uio_in;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

  assign uio_in = ((uio_oe & uio_out) | ~uio_oe) & ~uio_ext_low;

`ifdef UNSURE
  /* Uncertain sampling: a level that changed within UNSURE ps before a clock edge is seen, or not
     seen until the next clock, at random and for each pin on its own. That is what the first
     synchroniser flop does near its setup and hold window, and what unequal pad delays do. */
  reg  [15:0] late, hold = 0;
  wire [15:0] raw = {uio_in, ui_in};
  integer     seed = `UNSURE_SEED;
  always @(raw) late <= #(`UNSURE / 1000.0) raw;
  always @(posedge clk) hold <= #1 $random(seed);
  wire [15:0] seen = (hold & late) | (~hold & raw);
`else
  wire [15:0] seen = {uio_in, ui_in};
`endif

  tt_um_lucasew0_braavos user_project (
      .ui_in  (seen[7:0]),
      .uo_out (uo_out),
      .uio_in (seen[15:8]),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (ena),
      .clk    (clk),
      .rst_n  (rst_n)
  );

endmodule
