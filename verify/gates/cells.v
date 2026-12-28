// The standard cells of the IHP process that our layouts use, as plain logic without delays, for running the tests of this folder on a finished
// netlist (VERIFY_GATES in fuzz/design.py). Written from the functions in the PDK (sg13cmos5l_stdcell, Apache-2.0).
module sg13cmos5l_a21o_1(input A1, input A2, input B1, output X); assign X = ((A1&A2)|B1); endmodule
module sg13cmos5l_a21o_2(input A1, input A2, input B1, output X); assign X = ((A1&A2)|B1); endmodule
module sg13cmos5l_a21oi_1(input A1, input A2, input B1, output Y); assign Y = ~((A1&A2)|B1); endmodule
module sg13cmos5l_a21oi_2(input A1, input A2, input B1, output Y); assign Y = ~((A1&A2)|B1); endmodule
module sg13cmos5l_a221oi_1(input A1, input A2, input B1, input B2, input C1, output Y); assign Y = ~((A1&A2)|(B1&B2)|C1); endmodule
module sg13cmos5l_a22oi_1(input A1, input A2, input B1, input B2, output Y); assign Y = ~((A1&A2)|(B1&B2)); endmodule
module sg13cmos5l_and2_1(input A, input B, output X); assign X = (A&B); endmodule
module sg13cmos5l_and2_2(input A, input B, output X); assign X = (A&B); endmodule
module sg13cmos5l_and3_1(input A, input B, input C, output X); assign X = (A&B&C); endmodule
module sg13cmos5l_and3_2(input A, input B, input C, output X); assign X = (A&B&C); endmodule
module sg13cmos5l_and4_1(input A, input B, input C, input D, output X); assign X = (A&B&C&D); endmodule
module sg13cmos5l_and4_2(input A, input B, input C, input D, output X); assign X = (A&B&C&D); endmodule
module sg13cmos5l_antennanp(input A);  endmodule
module sg13cmos5l_buf_1(input A, output X); assign X = A; endmodule
module sg13cmos5l_buf_16(input A, output X); assign X = A; endmodule
module sg13cmos5l_buf_2(input A, output X); assign X = A; endmodule
module sg13cmos5l_buf_4(input A, output X); assign X = A; endmodule
module sg13cmos5l_buf_8(input A, output X); assign X = A; endmodule
module sg13cmos5l_decap_4();  endmodule
module sg13cmos5l_decap_8();  endmodule
module sg13cmos5l_dlygate4sd1_1(input A, output X); assign X = A; endmodule
module sg13cmos5l_dlygate4sd2_1(input A, output X); assign X = A; endmodule
module sg13cmos5l_dlygate4sd3_1(input A, output X); assign X = A; endmodule
module sg13cmos5l_fill_1();  endmodule
module sg13cmos5l_fill_2();  endmodule
module sg13cmos5l_fill_4();  endmodule
module sg13cmos5l_fill_8();  endmodule
module sg13cmos5l_inv_1(input A, output Y); assign Y = ~(A); endmodule
module sg13cmos5l_inv_16(input A, output Y); assign Y = ~(A); endmodule
module sg13cmos5l_inv_2(input A, output Y); assign Y = ~(A); endmodule
module sg13cmos5l_inv_4(input A, output Y); assign Y = ~(A); endmodule
module sg13cmos5l_inv_8(input A, output Y); assign Y = ~(A); endmodule
module sg13cmos5l_mux2_1(input A0, input A1, input S, output X); assign X = (~S&A0)|(S&A1); endmodule
module sg13cmos5l_mux2_2(input A0, input A1, input S, output X); assign X = (~S&A0)|(S&A1); endmodule
module sg13cmos5l_mux4_1(input A0, input A1, input A2, input A3, input S0, input S1, output X); assign X = (A0&(~S0&~S1))|(A1&(S0&~S1))|(A2&(~S0&S1))|(A3&(S0&S1)); endmodule
module sg13cmos5l_nand2_1(input A, input B, output Y); assign Y = ~(A&B); endmodule
module sg13cmos5l_nand2_2(input A, input B, output Y); assign Y = ~(A&B); endmodule
module sg13cmos5l_nand2b_1(input A_N, input B, output Y); assign Y = ~(~A_N&B); endmodule
module sg13cmos5l_nand2b_2(input A_N, input B, output Y); assign Y = ~(~A_N&B); endmodule
module sg13cmos5l_nand3_1(input A, input B, input C, output Y); assign Y = ~(A&B&C); endmodule
module sg13cmos5l_nand3b_1(input A_N, input B, input C, output Y); assign Y = ~(~A_N&B&C); endmodule
module sg13cmos5l_nand4_1(input A, input B, input C, input D, output Y); assign Y = ~(A&B&C&D); endmodule
module sg13cmos5l_nor2_1(input A, input B, output Y); assign Y = ~(A|B); endmodule
module sg13cmos5l_nor2_2(input A, input B, output Y); assign Y = ~(A|B); endmodule
module sg13cmos5l_nor2b_1(input A, input B_N, output Y); assign Y = ~(A|~B_N); endmodule
module sg13cmos5l_nor2b_2(input A, input B_N, output Y); assign Y = ~(A|~B_N); endmodule
module sg13cmos5l_nor3_1(input A, input B, input C, output Y); assign Y = ~(A|B|C); endmodule
module sg13cmos5l_nor3_2(input A, input B, input C, output Y); assign Y = ~(A|B|C); endmodule
module sg13cmos5l_nor4_1(input A, input B, input C, input D, output Y); assign Y = ~(A|B|C|D); endmodule
module sg13cmos5l_nor4_2(input A, input B, input C, input D, output Y); assign Y = ~(A|B|C|D); endmodule
module sg13cmos5l_o21ai_1(input A1, input A2, input B1, output Y); assign Y = ~((A1|A2)&B1); endmodule
module sg13cmos5l_or2_1(input A, input B, output X); assign X = (A|B); endmodule
module sg13cmos5l_or2_2(input A, input B, output X); assign X = (A|B); endmodule
module sg13cmos5l_or3_1(input A, input B, input C, output X); assign X = (A|B|C); endmodule
module sg13cmos5l_or3_2(input A, input B, input C, output X); assign X = (A|B|C); endmodule
module sg13cmos5l_or4_1(input A, input B, input C, input D, output X); assign X = (A|B|C|D); endmodule
module sg13cmos5l_or4_2(input A, input B, input C, input D, output X); assign X = (A|B|C|D); endmodule
module sg13cmos5l_tiehi(output L_HI); assign L_HI = 1; endmodule
module sg13cmos5l_tielo(output L_LO); assign L_LO = 0; endmodule
module sg13cmos5l_xnor2_1(input A, input B, output Y); assign Y = ~(A^B); endmodule
module sg13cmos5l_xor2_1(input A, input B, output X); assign X = (A^B); endmodule
// The cells that store
module sg13cmos5l_dfrbpq_1(input CLK, D, RESET_B, output reg Q); always @(posedge CLK or negedge RESET_B) if (!RESET_B) Q <= 0; else Q <= D; endmodule
module sg13cmos5l_dfrbpq_2(input CLK, D, RESET_B, output reg Q); always @(posedge CLK or negedge RESET_B) if (!RESET_B) Q <= 0; else Q <= D; endmodule
module sg13cmos5l_dlhq_1(input GATE, D, output reg Q); always_latch if (GATE) Q = D; endmodule
module sg13cmos5l_dllrq_1(input GATE_N, D, RESET_B, output reg Q); always_latch if (!RESET_B) Q = 0; else if (!GATE_N) Q = D; endmodule
module sg13cmos5l_lgcp_1(input CLK, GATE, output GCLK); reg on; always_latch if (!CLK) on = GATE; assign GCLK = CLK & on; endmodule
