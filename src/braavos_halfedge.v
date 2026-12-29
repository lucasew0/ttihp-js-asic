/*
 * SPDX-License-Identifier: Apache-2.0
 * One output of the chip that may change on both clock edges: after the rising edge it shows `first`, taken
 * at that edge, after the falling edge `second`. It is the XOR of a rising-edge and a falling-edge flop, of
 * which only one changes at a time, so it cannot glitch. The choice of the lane comes before these flops: only
 * the XOR stands between them and the pin, which leaves most of the half clock to the pin's own delay.
 * A flop that is hit by a particle is right again after the next edge.
 */
`default_nettype none

module braavos_halfedge (
    input  wire clk,
    input  wire first,
    input  wire second,
    output wire pin
);
  reg up, down;
  // Neither needs a reset, since the inputs are 0 during one. A simulator that starts with X does: X would never leave.
`ifdef SYNTHESIS
  wire up_v = up, down_v = down;
`else
  wire up_v = up === 1'b1, down_v = down === 1'b1;
`endif
  always @(posedge clk) up   <= down_v ^ first;
  always @(negedge clk) down <= up_v ^ second;
`ifdef SCL_sg13cmos5l_stdcell
  sg13cmos5l_xor2_1 u_x (.A(up), .B(down), .X(pin));
`else
  assign pin = up ^ down;
`endif
endmodule
