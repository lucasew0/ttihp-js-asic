// COUNT chips in a row. The host port of a chip hangs on uio4 to uio7 of the one before it, that of the first on a computer, or, with `closed`, on the
// last chip. A wire that nobody drives is held at rest by a resistor.
module kin_top (
    input  wire clk, input wire [CHIPS:0] rst_n,           // (a bit for each chip, the highest is not used)
    input  wire [CHIPS:0] plugged,                          // is the chip connected to the one before it?
    input  wire closed, input wire [7:0] host,
    input  wire [15:0] skip,                                // chip k misses k clocks of so many: every chip has its own clock. 0: all have the same
    input  wire [WIRES:0] heard, output wire [WIRES:0] said, output wire host_miso, output wire [CHIPS:0] calls
);
  wire [CHIPS:0] sck, csn, mosi, miso;
  reg  [15:0] turn;
  always @(posedge clk) turn <= !rst_n[0] || turn + 1 >= skip ? 0 : turn + 1;
  genvar k;
  generate for (k = 0; k < COUNT; k = k + 1) begin : c
    localparam B = k == 0 ? COUNT - 1 : k - 1;
    localparam F = k == COUNT - 1 ? 0 : k + 1;
    wire by_host = k == 0 && !closed;
    wire missed = skip != 0 && turn[3:0] == 0 && (turn >> 4) < k;
    reg  gate;
    always @(negedge clk) gate <= !missed;
    wire own = clk & gate;
    wire [7:0] out, oe, uo;
    wire [2:0] port = by_host ? {host[7:5]} : plugged[k] ? {sck[B], csn[B], mosi[B]} : 3'b010;
    tt_um_lucasew0_braavos u (.ui_in({port, 5'd0}), .uo_out(uo), .uio_in({(k != COUNT - 1 || closed) && plugged[F] ? miso[F] : 1'b0, 4'hF, heard[3*k+:3]}),
                              .uio_out(out), .uio_oe(oe), .ena(1'b1), .clk(own), .rst_n(rst_n[k]));
    assign mosi[k] = oe[4] & out[4];
    assign sck[k]  = oe[5] & out[5];
    assign csn[k]  = !oe[6] | out[6];
    assign miso[k] = uo[7];
    assign said[3*k+:3] = uo[2:0];
    assign calls[k] = csn[k];
  end endgenerate
  assign {sck[CHIPS], csn[CHIPS], mosi[CHIPS], miso[CHIPS], said[WIRES], calls[CHIPS]} = 0;
  assign host_miso = miso[0];
endmodule
