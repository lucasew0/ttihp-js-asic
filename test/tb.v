`default_nettype none
`timescale 1ns / 1ps

/* Testbench for BRAAVOS. The bidirectional pins are modelled as pulled-up wires:
   a pin reads 0 when the chip drives 0 or when the test pulls it low (uio_ext_low). */
module tb ();

  initial begin
`ifndef SDF
    $dumpfile("tb.fst");
    $dumpvars(0, tb);
`endif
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
`elsif SDF
  // Inputs change a fifth of a clock after the edge, as src/config.json tells the layout tools
  wire [15:0] seen;
  assign #(3.333) seen = {uio_in, ui_in};
  reg [8*400:1] sdf;
  initial if ($value$plusargs("sdf=%s", sdf)) $sdf_annotate(sdf, user_project);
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

`ifndef GL_TEST
  /* +steal_hold=L +steal_every=K: the byte-engine's request for the bus is refused for L clocks, as if the host had
     taken the bus; at once on every request (K = 0), or on the first one after K clocks without a refusal.
     +steal_from=A +steal_to=B: only while the program counter is between A and B. */
  integer steal_hold = 0, steal_every = 0, steal_from = 0, steal_to = 511, held = 0, since = 0;
  initial begin
    if (!$value$plusargs("steal_hold=%d", steal_hold)) steal_hold = 0;
    if (!$value$plusargs("steal_every=%d", steal_every)) steal_every = 0;
    if (!$value$plusargs("steal_from=%d", steal_from)) steal_from = 0;
    if (!$value$plusargs("steal_to=%d", steal_to)) steal_to = 511;
  end
  wire asks   = user_project.be_req & ~user_project.h_req;
  wire refuse = (asks === 1'b1) && held < steal_hold && (held > 0 || since >= steal_every)
                && user_project.be_pc >= steal_from && user_project.be_pc <= steal_to;
  always @(posedge clk) begin
    held  <= refuse ? held + 1 : asks === 1'b0 ? held : 0;
    since <= refuse ? 0 : since + 1;
  end
  always @(refuse) if (refuse) force user_project.be_gnt = 1'b0; else release user_project.be_gnt;
`endif

endmodule
