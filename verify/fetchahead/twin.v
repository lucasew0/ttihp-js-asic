// The byte-engine before the change and the new one with fetching ahead off, on one bus.
`default_nettype none
module twin (
    input wire clk, input wire rst, input wire run, input wire stall, input wire [15:0] rdata, input wire [7:0] events,
    output wire [42:0] bus0, output wire [42:0] bus1);
  wire q0, q1, w0, w1, h0, h1;
  wire [8:0]  p0, p1;
  wire [15:0] a0, a1, d0, d1;
  reg  v1, v2;                                              // reads take two clocks; both ask for the same ones
  always @(posedge clk) begin v1 <= ~rst & q0 & ~w0 & ~stall; v2 <= ~rst & v1; end
  old_byte_engine o (.clk(clk), .rst(rst), .run(run), .bus_req(q0), .bus_we(w0), .bus_addr(a0), .bus_wdata(d0),
      .bus_gnt(q0 & ~stall), .bus_rvalid(v2), .bus_rdata(rdata), .events(events), .halted(h0), .pc_o(p0));
  braavos_byte_engine n (.clk(clk), .rst(rst), .run(run), .fast(1'b0), .bus_req(q1), .bus_we(w1), .bus_addr(a1), .bus_wdata(d1),
      .bus_gnt(q1 & ~stall), .bus_rvalid(v2), .bus_rdata(rdata), .host_we(1'b0), .host_wa(9'd0), .events(events), .halted(h1), .pc_o(p1));
  // program counter, request, halted, then address, write and data where they mean something
  assign bus0 = {p0, q0, h0, q0 ? a0 : 16'd0, q0 & w0 ? d0 : 16'd0}, bus1 = {p1, q1, h1, q1 ? a1 : 16'd0, q1 & w1 ? d1 : 16'd0};
endmodule
