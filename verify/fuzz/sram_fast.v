// The IHP SRAM macro as plain synchronous memory: same ports, no timing checks, no BIST.
// The cocotb tests in test/ use IHP's own model; this one is for speed.
module RM_IHPSG13_1P_512x16_c2_bm_bist (
    input A_CLK, A_MEN, A_WEN, A_REN, input [8:0] A_ADDR, input [15:0] A_DIN, input A_DLY,
    output reg [15:0] A_DOUT, input [15:0] A_BM,
    input A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, input [8:0] A_BIST_ADDR, input [15:0] A_BIST_DIN, A_BIST_BM
);
  reg [15:0] mem [0:511];
  // As in the model, also when everything else starts at random: tests may read words that nobody wrote.
  integer i;
  initial for (i = 0; i < 512; i = i + 1) mem[i] = 16'd0;
  always @(posedge A_CLK) if (A_MEN) begin
    if (A_WEN) mem[A_ADDR] <= (A_DIN & A_BM) | (mem[A_ADDR] & ~A_BM);
    if (A_REN) A_DOUT <= mem[A_ADDR];
  end
endmodule
