/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS lab: fault injector. Pin faults act between the crossbar and the pads; coded faults act
 * inside a bit-engine, before line coding, so the rest of the frame stays well formed.
 *
 * act: [2:0] what   0 nothing (still an event), 1 low, 2 high, 3 invert, 4 release, 5 hold,
 *                   6 send the next data bits inverted (the CRC sees the true ones),
 *                   7 send the next stuff bits with the wrong level
 *      [4:3] engine for 6 and 7,  [5] also start the player
 * width: clocks for 1..5 (0 = until cleared), bits for 6 and 7
 *
 * Electrical rule: a pin that is open-drain, or that no engine owns, is never driven high, whatever
 * is configured. A push-pull pin is only driven high while its engine drives it.
 */
`default_nettype none

module braavos_lab_fault #(parameter NP = 14) (
    input  wire          clk,
    input  wire          rst,
    input  wire          fire,
    input  wire          clear,
    input  wire [5:0]    act,
    input  wire [NP-1:0] pins,
    input  wire [15:0]   width,
    input  wire [3:0]    used_data,     // engine sends a data bit in this clock
    input  wire [3:0]    used_stuff,    // engine sends a stuff bit in this clock

    input  wire [NP-1:0] in_out, in_oe, in_od,
    output wire [NP-1:0] out, oe,

    output wire [3:0]    flip,
    output wire [3:0]    bad_stuff,
    output reg           active,
    output wire          start,         // one clock, before the first faulty clock
    output wire          stop
);
  reg  [15:0] w;
  reg         forever_q;
  wire        coded = (act[2:1] == 2'b11);
  wire        used  = act[0] ? used_stuff[act[4:3]] : used_data[act[4:3]];
  wire        dec   = active & ~forever_q & (coded ? used : 1'b1);
  assign start = fire & ~active & ~clear;
  assign stop  = active & (clear | (dec & (w == 16'd1)));

  always @(posedge clk) begin
    if (rst) begin
      active <= 1'b0; w <= 16'd0; forever_q <= 1'b0;
    end else if (start) begin
      active <= (act[2:0] != 3'd0); w <= width; forever_q <= (width == 16'd0);
    end else begin
      if (stop) active <= 1'b0;
      if (dec)  w <= w - 16'd1;
    end
  end

  assign flip      = {3'd0, active & (act[2:0] == 3'd6)} << act[4:3];
  assign bad_stuff = {3'd0, active & (act[2:0] == 3'd7)} << act[4:3];

  reg [NP-1:0] last_out, last_oe;      // what the pads showed one clock ago, for hold
  always @(posedge clk) begin
    if (rst) begin last_out <= {NP{1'b0}}; last_oe <= {NP{1'b0}}; end
    else begin last_out <= out; last_oe <= oe; end
  end

  genvar g;
  generate
    for (g = 0; g < NP; g = g + 1) begin : g_pin
      reg o, e;
      always @* begin
        o = in_out[g]; e = in_oe[g];
        if (active && pins[g]) begin
          case (act[2:0])
            3'd1: begin o = 1'b0; e = 1'b1; end
            3'd2: begin o = 1'b1; e = in_od[g] ? 1'b0 : in_oe[g]; end
            3'd3: begin o = ~in_out[g]; e = in_od[g] ? ~in_oe[g] : in_oe[g]; end
            3'd4: begin o = 1'b0; e = 1'b0; end
            3'd5: begin o = last_out[g]; e = last_oe[g]; end
            default: ;
          endcase
        end
      end
      assign out[g] = o & ~in_od[g];
      assign oe[g]  = e;
    end
  endgenerate
endmodule
