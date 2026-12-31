// The clock as a value. A clock net is 1 in a step in which it has a rising edge, so buffers pass it on, an inverter
// makes the falling edge of it, and a clock gate is an AND. That is exact as long as the gate's enable is settled before the edge, which timing analysis checks.
module sg13cmos5l_lgcp_1 (input CLK, GATE, output GCLK); assign GCLK = CLK & GATE; endmodule
module sg13cmos5l_dfrbpq_1 (input CLK, D, RESET_B, output reg Q);
  always @($global_clock) if (CLK) Q <= D; else if (!RESET_B) Q <= 1'b0;
endmodule
module sg13cmos5l_dfrbpq_2 (input CLK, D, RESET_B, output reg Q);
  always @($global_clock) if (CLK) Q <= D; else if (!RESET_B) Q <= 1'b0;
endmodule
// A word of the program store opens for the high half of the clock, and its data is held during that half.
module sg13cmos5l_dlhq_1 (input GATE, D, output reg Q); always @($global_clock) if (GATE) Q <= D; endmodule
module sg13cmos5l_dllrq_1 (input GATE_N, D, RESET_B, output Q); assign Q = GATE_N & RESET_B & D; endmodule
