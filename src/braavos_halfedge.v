/*
 * SPDX-License-Identifier: Apache-2.0
 * One output of the chip that may change on both clock edges. At the rising edge it takes the lane's level for
 * both halves of the clock to come: `rise` for the first half, `fall` for the second. The pin shows `high` or
 * `low` for it. The levels come late in the clock and so pass nothing but the last multiplexer.
 * The pin is the XOR of a rising-edge and a falling-edge flop, of which only one changes at a time, so it cannot
 * glitch. Only the XOR stands between them and the pin, which leaves most of the half clock to the pin's own
 * delay, and `later` stands right beside them. A flop that is hit by a particle is right again after a clock.
 */
`default_nettype none

module braavos_halfedge (
    input  wire clk,
    input  wire rise,
    input  wire fall,
    input  wire low,
    input  wire high,
    output wire pin
);
  reg up, down, later;
  // Neither needs a reset, since the inputs are 0 during one. A simulator that starts with X does: X would never leave.
`ifdef SYNTHESIS
  wire up_v = up, down_v = down;
`else
  wire up_v = up === 1'b1, down_v = down === 1'b1;
`endif
  wire up_n, later_n;
`ifdef SCL_sg13cmos5l_stdcell
  sg13cmos5l_mux2_1 u_m (.A0(down_v ^ low), .A1(down_v ^ high), .S(rise), .X(up_n));
  sg13cmos5l_mux2_1 u_l (.A0(low), .A1(high), .S(fall), .X(later_n));
`else
  assign up_n = down_v ^ (rise ? high : low);
  assign later_n = fall ? high : low;
`endif
  always @(posedge clk) begin up <= up_n; later <= later_n; end
  always @(negedge clk) down <= up_v ^ later;
`ifdef SCL_sg13cmos5l_stdcell
  sg13cmos5l_xor2_1 u_x (.A(up), .B(down), .X(pin));
`else
  assign pin = up ^ down;
`endif
endmodule
