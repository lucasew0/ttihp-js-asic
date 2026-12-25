// What the chip's IHP cells become on an FPGA: the program store and the SRAM.
`default_nettype none

// src/braavos_store.v in flops. The write is registered first, so that a word is readable on the same
// clock as from the latches.
module braavos_store (
    input wire clk, input wire we, input wire [4:0] waddr, input wire [15:0] wdata, input wire [4:0] raddr,
    output wire [15:0] rdata
);
  (* ramstyle = "logic" *) reg [15:0] mem [0:31];
  reg        we_q = 1'b0;
  reg [4:0]  waddr_q;
  reg [15:0] wdata_q;
  assign rdata = (we_q && waddr_q == raddr) ? wdata_q : mem[raddr];
  always @(posedge clk) begin
    we_q <= we; waddr_q <= waddr; wdata_q <= wdata;
    if (we_q) mem[waddr_q] <= wdata_q;
  end
endmodule

// The IHP SRAM macro as one M9K block
module RM_IHPSG13_1P_512x16_c2_bm_bist (
    input wire A_CLK, A_MEN, A_WEN, A_REN, input wire [8:0] A_ADDR, input wire [15:0] A_DIN, input wire A_DLY,
    output reg [15:0] A_DOUT, input wire [15:0] A_BM,
    input wire A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, input wire [8:0] A_BIST_ADDR,
    input wire [15:0] A_BIST_DIN, A_BIST_BM
);
  (* ramstyle = "M9K" *) reg [15:0] mem [0:511];
  always @(posedge A_CLK) if (A_MEN) begin
    if (A_WEN) mem[A_ADDR] <= A_DIN;            // the chip always writes whole words
    else       A_DOUT <= mem[A_ADDR];
  end
endmodule
