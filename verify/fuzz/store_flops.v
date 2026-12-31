/* For Verilator, in tests that change a program while it runs. Verilator lets an opening latch pass its new word to the flops
   on the very same edge, a clock before Icarus and the gates do. This is braavos_store with flops instead of latches:
   a word is readable from the same clock as on the chip. */
`default_nettype none

module braavos_store (
    input  wire        clk,
    input  wire        we,
    input  wire [4:0]  waddr,
    input  wire [15:0] wdata,
    input  wire [4:0]  raddr,
    output wire [15:0] rdata
);
  reg [15:0] mem [0:31];
  reg        we_q;
  reg [4:0]  waddr_q;
  reg [15:0] wdata_q;
  assign rdata = mem[raddr];
  always @(posedge clk) begin
    we_q <= we;
    if (we) begin waddr_q <= waddr; wdata_q <= wdata; end
    if (we_q) mem[waddr_q] <= wdata_q;
  end
endmodule
