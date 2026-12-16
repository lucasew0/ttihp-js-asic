`timescale 1ns/1ps
// Dump one pin sample per system clock for one SPI_Master transfer, with a CS
// signal and a simple peripheral model on MISO (sends BYTE_MISO).
module tb;
  parameter MODE = 0;
  parameter [7:0] BYTE_MOSI = 8'hA5;
  parameter [7:0] BYTE_MISO = 8'hBA;
  parameter HALF = 2;
  localparam CPOL = (MODE == 2 || MODE == 3);
  localparam CPHA = (MODE == 1 || MODE == 3);
  reg clk = 0, rst_l = 0, txdv = 0, cs = 1;
  reg [7:0] txb = 0;
  wire txready, rxdv, sclk, mosi;
  wire [7:0] rxb;
  wire miso;
  SPI_Master #(.SPI_MODE(MODE), .CLKS_PER_HALF_BIT(HALF)) dut (
    .i_Rst_L(rst_l), .i_Clk(clk), .i_TX_Byte(txb), .i_TX_DV(txdv),
    .o_TX_Ready(txready), .o_RX_DV(rxdv), .o_RX_Byte(rxb),
    .o_SPI_Clk(sclk), .i_SPI_MISO(miso), .o_SPI_MOSI(mosi));
  always #5 clk = ~clk;

  // Peripheral: drives MISO only while CS is low.
  integer idx = 7;
  reg bit_out = 0;
  assign miso = (cs == 1'b0) ? bit_out : 1'bz;
  always @(negedge cs) begin
    idx = 7;
    if (CPHA == 0) bit_out = BYTE_MISO[7];       // first bit must be there before edge 1
  end
  always @(sclk) if (cs == 1'b0) begin
    if ((sclk != CPOL) == 1'b1) begin            // leading edge
      if (CPHA == 1) begin bit_out = (idx >= 0) ? BYTE_MISO[idx] : 1'b0; idx = idx - 1; end
    end else begin                               // trailing edge
      if (CPHA == 0) begin idx = idx - 1; bit_out = (idx >= 0) ? BYTE_MISO[idx] : 1'b0; end
    end
  end

  // One line per system clock: cycle sclk cs mosi miso
  integer cyc = 0;
  always @(posedge clk) begin
    $display("T %0d %b %b %b %b", cyc, sclk, cs, mosi, miso);
    cyc = cyc + 1;
  end

  initial begin
    #23 rst_l = 1;
    repeat (6) @(posedge clk);
    cs <= 0;
    repeat (4) @(posedge clk);
    txb <= BYTE_MOSI; txdv <= 1;
    @(posedge clk); txdv <= 0;
    wait (txready == 0); wait (txready == 1);
    repeat (4) @(posedge clk);
    cs <= 1;
    repeat (6) @(posedge clk);
    $display("RX 0x%h", rxb);
    $finish;
  end
endmodule
