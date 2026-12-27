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
  assign pin = up ^ down;
endmodule
