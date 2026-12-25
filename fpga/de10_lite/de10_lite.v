// BRAAVOS on the Terasic DE10-Lite: tilt the board and the chip reads the ADXL345 accelerometer on it.
// The red LEDs show a dot that rolls with the tilt, HEX5-4 the sensor's ID (E5), HEX2-0 the X reading.
//
//   KEY0        reset                KEY1     hold: LEDs show the Y axis instead of X
//   SW9 up      an outside host drives the chip's SPI port on GPIO 8 (SCK), 9 (CS), 10 (MOSI), 11 (MISO)
//   GPIO 0-7    the chip's uio pins; GPIO 12-15: uo[0], uo[4], uo[5], uo[6]
`default_nettype none
module de10_lite #(parameter BOOT_LENGTH = `BOOT_LENGTH) (
    input  wire        MAX10_CLK1_50,
    input  wire [1:0]  KEY,
    input  wire [9:0]  SW,
    output wire [9:0]  LEDR,
    output wire [7:0]  HEX0, HEX1, HEX2, HEX3, HEX4, HEX5,
    output wire        GSENSOR_CS_N, GSENSOR_SCLK, GSENSOR_SDI,
    input  wire        GSENSOR_SDO,
    inout  wire [15:0] GPIO
);
  // 25 MHz: the chip is timed for 60 MHz in its own process, an FPGA of this class is slower
  reg clk = 1'b0;
  always @(posedge MAX10_CLK1_50) clk <= ~clk;

  reg [15:0] por = 16'd0;                       // hold reset for 2.6 ms after power-up or KEY0
  reg [1:0]  key0 = 2'b00;
  always @(posedge clk) begin
    key0 <= {key0[0], KEY[0]};
    if (!key0[1]) por <= 16'd0;
    else if (!(&por)) por <= por + 16'd1;
  end
  wire rst_n = &por;

  wire sck, cs_n, mosi, fresh;
  wire [15:0] id, x, y;
  wire [7:0] uo, uio_in, uio_out, uio_oe;
  loader #(.LENGTH(BOOT_LENGTH)) host (.clk(clk), .rst_n(rst_n & ~SW[9]), .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(uo[7]),
      .id(id), .x(x), .y(y), .fresh(fresh));
  wire [2:0] port = SW[9] ? {GPIO[8], GPIO[9], GPIO[10]} : {sck, cs_n, mosi};

  tt_um_lucasew0_braavos chip (.ui_in({port, 4'd0, GSENSOR_SDO}), .uo_out(uo), .uio_in(uio_in), .uio_out(uio_out),
      .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  assign GSENSOR_SCLK = uo[1];                  // the chip's outputs are low until its pins are set up
  assign GSENSOR_SDI  = uo[2];
  assign GSENSOR_CS_N = uo[3];

  genvar i;
  generate for (i = 0; i < 8; i = i + 1) begin : g_uio
    assign GPIO[i] = uio_oe[i] ? uio_out[i] : 1'bz;
    assign uio_in[i] = GPIO[i];
  end endgenerate
  assign GPIO[10:8]  = 3'bzzz;
  assign GPIO[11]    = SW[9] ? uo[7] : 1'bz;
  assign GPIO[15:12] = {uo[6:4], uo[0]};

  // 1 g is 256. Ten LEDs from -320 to 319, a dot at each end when it is out of range.
  wire signed [15:0] tilt = KEY[1] ? x : y;
  wire signed [15:0] moved = tilt + 16'sd320;
  wire [3:0] spot = (moved < 0) ? 4'd0 : (moved > 16'sd639) ? 4'd9 : moved[9:6];
  assign LEDR = (id[7:0] == 8'hE5) ? (10'd1 << spot) : 10'd0;

  wire [15:0] size = x[15] ? -x : x;
  hex_digit h0 (.v(size[3:0]), .on(1'b1), .seg(HEX0));
  hex_digit h1 (.v(size[7:4]), .on(1'b1), .seg(HEX1));
  hex_digit h2 (.v(size[11:8]), .on(1'b1), .seg(HEX2));
  assign HEX3 = x[15] ? 8'b10111111 : 8'hFF;    // minus sign
  hex_digit h4 (.v(id[3:0]), .on(1'b1), .seg(HEX4));
  hex_digit h5 (.v(id[7:4]), .on(1'b1), .seg(HEX5));
endmodule

// Segments are lit by 0; bit 0 is the top one, then clockwise, 6 is the middle, 7 the point
module hex_digit (input wire [3:0] v, input wire on, output wire [7:0] seg);
  reg [6:0] s;
  always @* case (v)
    4'h0: s = 7'h3F; 4'h1: s = 7'h06; 4'h2: s = 7'h5B; 4'h3: s = 7'h4F; 4'h4: s = 7'h66; 4'h5: s = 7'h6D; 4'h6: s = 7'h7D; 4'h7: s = 7'h07;
    4'h8: s = 7'h7F; 4'h9: s = 7'h6F; 4'hA: s = 7'h77; 4'hB: s = 7'h7C; 4'hC: s = 7'h39; 4'hD: s = 7'h5E; 4'hE: s = 7'h79; default: s = 7'h71;
  endcase
  assign seg = {1'b1, on ? ~s : 7'h7F};
endmodule
