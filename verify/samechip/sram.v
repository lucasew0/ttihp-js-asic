// Stands for any memory: what it answers may hang only on what it has been asked. Its inputs are compared.
module RM_IHPSG13_1P_512x16_c2_bm_bist (input A_CLK, A_MEN, A_WEN, A_REN, input [8:0] A_ADDR, input [15:0] A_DIN, input A_DLY,
  output [15:0] A_DOUT, input [15:0] A_BM, input A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
  input [8:0] A_BIST_ADDR, input [15:0] A_BIST_DIN, A_BIST_BM);
  reg [100:0] asked;
  always @($global_clock) if (A_CLK) asked <= {A_MEN, A_WEN, A_REN, A_ADDR, A_DIN, A_DLY, A_BM, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN, A_BIST_ADDR, A_BIST_DIN, A_BIST_CLK, A_BIST_BM};
  assign A_DOUT = asked[15:0] ^ asked[31:16] ^ asked[47:32] ^ asked[63:48] ^ asked[79:64] ^ asked[95:80] ^ asked[100:96];
endmodule
