// braavos_store.v with its latches written as registers: a word takes the held data on the clock after the write
module braavos_store (input clk, we, input [4:0] waddr, input [15:0] wdata, input [4:0] raddr, output [15:0] rdata);
  wire [15:0] mem [0:31];
  assign rdata = mem[raddr];
  reg we_q; reg [4:0] waddr_q; reg [15:0] wdata_q;
  wire [15:0] wdata_l = wdata_q;
  always @(posedge clk) begin we_q <= we; if (we) begin waddr_q <= waddr; wdata_q <= wdata; end end
  genvar w;
  generate for (w = 0; w < 32; w = w + 1) begin : g_word
    reg [15:0] word;
    always @(posedge clk) if (we_q & (waddr_q == w)) word <= wdata_l;
    assign mem[w] = word;
  end endgenerate
endmodule
