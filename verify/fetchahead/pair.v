// Two byte-engines, the old and the new, each with its own memory and its own delays, running the same program.
// Every instruction either one runs is written down; the C++ side compares the two lists.
`default_nettype none
module port #(parameter SEED = 0) (
    input wire clk, input wire rst, input wire load, input wire [8:0] la, input wire [15:0] ld, input wire stall,
    input wire req, input wire we, input wire own, input wire [15:0] addr, input wire [15:0] wdata,
    output wire gnt, output wire rvalid, output wire [15:0] rdata);
  reg [15:0] m [0:511];
  reg [15:0] nth, d1, d2;
  reg v1, v2;
  assign gnt = req & ~stall, rvalid = v2, rdata = d2;
  // an IN returns a number that depends on how many INs came before it, not on the clock
  wire [15:0] mixed = (nth * 16'h9E37) ^ (nth >> 3) ^ addr;
  always @(posedge clk) begin
    if (load) m[la] <= ld;
    v1 <= gnt & ~we & ~rst; v2 <= v1 & ~rst; d2 <= d1;
    d1 <= addr[15:14] == 2'b00 ? m[addr[8:0]] : nth[2:0] == 3'd0 ? 16'd0 : mixed;
    if (gnt & we & ~rst & addr[15:14] == 2'b00) m[addr[8:0]] <= wdata;
    if (rst) nth <= 16'd1; else if (gnt & own & addr[15:14] != 2'b00) nth <= nth + 16'd1;
  end
endmodule

module pair (
    input wire clk, input wire rst, input wire load, input wire [8:0] la, input wire [15:0] ld,
    input wire stall0, input wire stall1, input wire fast, input wire run0, input wire run1, input wire [7:0] ev0, input wire [7:0] ev1,
    output wire ran0, output wire ran1, output wire [140:0] was0, output wire [140:0] was1,
    output wire put0, output wire put1, output wire [31:0] w0, output wire [31:0] w1, output wire h0, output wire h1,
    output wire apart);      // the two buses differ on this clock
  wire q0, q1, e0, e1, g0, g1, v0, v1; wire [15:0] a0, a1, o0, o1, i0, i1;
  wire own0 = a.state == 3'd3, own1 = b.data;
  port p0 (clk, rst, load, la, ld, stall0, q0, e0, own0, a0, o0, g0, v0, i0);
  port p1 (clk, rst, load, la, ld, stall1, q1, e1, own1, a1, o1, g1, v1, i1);
  old_byte_engine a (.clk(clk), .rst(rst), .run(run0), .bus_req(q0), .bus_we(e0), .bus_addr(a0), .bus_wdata(o0),
      .bus_gnt(g0), .bus_rvalid(v0), .bus_rdata(i0), .events(ev0), .halted(h0), .pc_o());
  braavos_byte_engine b (.clk(clk), .rst(rst), .run(run1), .fast(fast), .bus_req(q1), .bus_we(e1), .bus_addr(a1), .bus_wdata(o1),
      .bus_gnt(g1), .bus_rvalid(v1), .bus_rdata(i1), .host_we(1'b0), .host_wa(9'd0), .events(ev1), .halted(h1), .pc_o());
  assign ran0 = a.state == 3'd2, ran1 = b.go;
  wire [8:0] at0 = a.pc - 9'd1;
  assign was0 = {at0, a.ir, a.fz, a.fc, a.fn, a.r[1], a.r[2], a.r[3], a.r[4], a.r[5], a.r[6], a.r[7], 1'b0};
  assign was1 = {b.pc, b.ir, b.fz, b.fc, b.fn, b.r[1], b.r[2], b.r[3], b.r[4], b.r[5], b.r[6], b.r[7], 1'b0};
  assign apart = q0 != q1 || (q0 && (e0 != e1 || a0 != a1 || (e0 && o0 != o1))) || h0 != h1;
  assign put0 = g0 & e0, put1 = g1 & e1, w0 = {a0, o0}, w1 = {a1, o1};
endmodule
