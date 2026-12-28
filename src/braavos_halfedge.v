/*
 * SPDX-License-Identifier: Apache-2.0
 * Half-clock output edges for one lane. `level` is the lane's registered value and `next` the value
 * it takes at this clock edge. With `late` the pin follows half a clock after `level` does.
 * The pin is the XOR of a rising-edge and a falling-edge flop, of which only one changes at a time,
 * so the pin cannot glitch. `next` == `level` at every clock edge means no change.
 */
`default_nettype none

module braavos_halfedge (
    input  wire clk,
    input  wire rst,
    input  wire next,
    input  wire level,
    input  wire late,
    input  wire inv,    // turns the pin over; stands still during a transfer
    output wire pin
);
  reg up, pend, down;
  always @(posedge clk) begin
    if (rst) begin
      up <= 1'b1; pend <= 1'b0;
    end else begin
      up   <= up ^ ((next ^ level) & ~late);
      pend <= (next ^ level) & late;
    end
  end
  always @(negedge clk) down <= rst ? 1'b0 : down ^ pend;
  // `inv` joins the flop that has a whole clock, so that one gate follows the flop that has half
`ifdef SCL_sg13cmos5l_stdcell
  wire x;
  sg13cmos5l_xor2_1 u_x (.A(up ^ inv), .B(down), .X(x));
  sg13cmos5l_buf_4  u_b (.A(x), .X(pin));
`else
  assign pin = (up ^ inv) ^ down;
`endif
endmodule

/*
 * One of 16 lanes for one pin: `sel` is one-hot or all zero and stands still, `in` may move on the
 * falling edge. `also` stands still too: the pin is 1 whatever the lanes do. Fixed cells, because synthesis does not know that this path has half a clock only
 * and builds a chain of up to seven gates.
 */
module braavos_pick #(parameter ALSO = 1) (
    input  wire [15:0] sel,
    input  wire [15:0] in,
    input  wire        also,
    output wire        y
);
`ifdef SCL_sg13cmos5l_stdcell
  wire [7:0] p;
  wire [1:0] q;
  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : g_pair
      sg13cmos5l_a22oi_1 u_p (.A1(in[2*i]), .A2(sel[2*i]), .B1(in[2*i+1]), .B2(sel[2*i+1]), .Y(p[i]));
    end
    for (i = 0; i < 2; i = i + 1) begin : g_four
      sg13cmos5l_nand4_1 u_q (.A(p[4*i]), .B(p[4*i+1]), .C(p[4*i+2]), .D(p[4*i+3]), .Y(q[i]));
    end
  endgenerate
  // A strong last cell: the wire to the pin is up to half a chip long
  wire n;
  generate
    if (ALSO) begin : g_also
      sg13cmos5l_nor3_2 u_n (.A(also), .B(q[0]), .C(q[1]), .Y(n));
    end else begin : g_n
      sg13cmos5l_nor2_2 u_n (.A(q[0]), .B(q[1]), .Y(n));
    end
  endgenerate
  sg13cmos5l_inv_8 u_y (.A(n), .Y(y));
`else
  assign y = |(sel & in) | (ALSO & also);
`endif
endmodule
