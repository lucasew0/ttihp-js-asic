// The whole DE10-Lite design with a model of the accelerometer, written from the ADXL345 data sheet
`default_nettype none
module bench_board (
    input wire clk, input wire [1:0] key, input wire [9:0] sw, output wire [9:0] led, output wire [7:0] hex0, output wire [7:0] hex1,
    output wire [7:0] hex2, output wire [7:0] hex3, output wire [7:0] hex4, output wire [7:0] hex5,
    input wire [15:0] ax, input wire [15:0] ay, output reg [7:0] power, output reg [7:0] format,
    output wire wire_clk, output wire wire_mosi, output wire wire_miso, output wire wire_cs
);
  tri1 [15:0] gpio;
  de10_lite board (.MAX10_CLK1_50(clk), .KEY(key), .SW(sw), .LEDR(led), .HEX0(hex0), .HEX1(hex1), .HEX2(hex2), .HEX3(hex3),
      .HEX4(hex4), .HEX5(hex5), .GSENSOR_CS_N(wire_cs), .GSENSOR_SCLK(wire_clk), .GSENSOR_SDI(wire_mosi), .GSENSOR_SDO(wire_miso),
      .GPIO(gpio));

  // SPI mode 3: samples on the rising edge, moves SDO on the falling edge; bit 7 read, bit 6 many, then the address
  reg [7:0] sr, tx;
  reg [3:0] n;
  reg       head, rd, many;
  reg [5:0] a;
  reg       c1, s1;
  reg       sdo;
  assign wire_miso = sdo;
  // Data registers only move while measuring (POWER_CTL bit 3) and hold still during a read
  reg [15:0] x, y;
  function [7:0] value(input [5:0] at);
    case (at)
      6'h00: value = 8'hE5;
      6'h2D: value = power;
      6'h31: value = format;
      6'h32: value = x[7:0];
      6'h33: value = x[15:8];
      6'h34: value = y[7:0];
      6'h35: value = y[15:8];
      default: value = 8'h00;
    endcase
  endfunction
  initial begin power = 0; format = 0; x = 0; y = 0; sdo = 1; n = 0; head = 1; c1 = 1; end
  wire [7:0] now = {sr[6:0], wire_mosi};
  always @(posedge clk) begin
    c1 <= wire_clk;
    if (wire_cs) begin
      n <= 0; head <= 1; sdo <= 1;
      if (power[3]) begin x <= ax; y <= ay; end
    end else if (wire_clk && !c1) begin
      sr <= now; n <= n + 1;
      if (n == 7) begin
        n <= 0; head <= 0;
        if (head) begin rd <= now[7]; many <= now[6]; a <= now[5:0]; tx <= value(now[5:0]); end
        else begin
          if (!rd && a == 6'h2D) power <= now;
          if (!rd && a == 6'h31) format <= now;
          if (many) begin a <= a + 1; tx <= value(a + 6'd1); end
        end
      end
    end else if (!wire_clk && c1 && !head && rd) begin
      sdo <= tx[7]; tx <= {tx[6:0], 1'b0};
    end
  end
endmodule
