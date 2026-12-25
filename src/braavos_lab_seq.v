/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS lab: pin matcher and event sequencer.
 */
`default_nettype none

// Hits for one clock when the masked levels match and one of the chosen edges happens in the same
// clock. With no edge chosen it hits when the levels start to match.
module braavos_lab_match (
    input  wire        clk,
    input  wire [7:0]  p, p_d,          // channel levels now and one clock ago
    input  wire [15:0] cfg_lev,         // [15:8] mask, [7:0] value
    input  wire [15:0] cfg_edge,        // [15:8] rising, [7:0] falling
    output reg         hit
);
  wire lev   = ((p   & cfg_lev[15:8]) == (cfg_lev[7:0] & cfg_lev[15:8]));
  wire lev_d = ((p_d & cfg_lev[15:8]) == (cfg_lev[7:0] & cfg_lev[15:8]));
  wire edg   = |((p & ~p_d & cfg_edge[15:8]) | (~p & p_d & cfg_edge[7:0]));
  always @(posedge clk) hit <= lev & ((cfg_edge == 16'd0) ? ~lev_d : edg);
endmodule

// "After event A, count N of event B, wait D clocks, fire."
// cfg: [4:0] A, [9:5] B, [10] repeat, [11] a new A restarts the count
module braavos_lab_seq (
    input  wire        clk,
    input  wire        rst,
    input  wire [31:0] ev,
    input  wire        arm,
    input  wire        disarm,
    input  wire [11:0] cfg,
    input  wire [15:0] n,
    input  wire [15:0] d,
    output wire        fire,            // D clocks after the last event, in the event's own clock for D = 0
    output wire        armed
);
  localparam IDLE = 2'd0, WAITA = 2'd1, COUNT = 2'd2, DELAY = 2'd3;
  reg [1:0]  st;
  reg [15:0] c;
  wire a = ev[cfg[4:0]];
  wire b = ev[cfg[9:5]];
  reg n0, d0;                         // settled before the arm command can come, and off the slow path
  always @(posedge clk) begin n0 <= (n == 16'd0); d0 <= (d == 16'd0); end
  wire one     = (c == 16'd1);
  wire restart = (st == COUNT) & cfg[11] & a;
  wire found   = ((st == WAITA) & a & n0) | ((st == COUNT) & b & one & ~restart);
  assign fire  = (found & d0) | ((st == DELAY) & one);
  assign armed = (st != IDLE);

  always @(posedge clk) begin
    if (rst | disarm)  begin st <= IDLE; c <= 16'd0; end
    else if (arm)      st <= WAITA;
    else if (fire)     st <= cfg[10] ? WAITA : IDLE;
    else if (found)    begin st <= DELAY; c <= d; end
    else if (((st == WAITA) & a) | restart) begin st <= COUNT; c <= n; end
    else if ((st == DELAY) | ((st == COUNT) & b)) c <= c - 16'd1;
  end
endmodule
