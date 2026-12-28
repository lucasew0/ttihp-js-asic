// The byte-engine with the chip's bus and one word of memory, at any address `at` that never changes.
// Whatever happens at the other addresses is an input, so the proof covers all 512 words.
`default_nettype none
module watch (
    input wire clk, input wire rst, input wire run, input wire fast, input wire [7:0] events,
    input wire h_req, input wire h_we, input wire [15:0] h_addr, input wire [15:0] h_wdata,
    input wire [15:0] other,                                    // what a read anywhere else returns
    input wire [8:0] at,
    output wire kept, output wire halted, output wire go, output wire [8:0] pc, output wire [15:0] ir);
  reg [15:0] word, d1, d2;
  reg        v1, v2, host_we;
  reg [8:0]  host_wa;
  wire        req, we;
  wire [15:0] a, wd;
  wire        gnt  = req & ~h_req;
  wire        use_ = h_req | gnt;
  wire        w    = h_req ? h_we : we;
  wire [15:0] ad   = h_req ? h_addr : a;
  wire        hit  = ad[15:14] == 2'b00 && !ad[9] && ad[8:0] == at;   // bit 9: the second memory, never fetched from
  always @(posedge clk) begin
    v1 <= ~rst & gnt & ~w; v2 <= ~rst & v1;
    d1 <= hit ? word : other; d2 <= d1;
    if (use_ && w && hit) word <= h_req ? h_wdata : wd;
    host_we <= ~rst & h_req & h_we & (h_addr[15:14] == 2'b00) & ~h_addr[9]; host_wa <= h_addr[8:0];
  end
  braavos_byte_engine u (.clk(clk), .rst(rst), .run(run), .fast(fast), .bus_req(req), .bus_we(we), .bus_addr(a), .bus_wdata(wd),
      .bus_gnt(gnt), .bus_rvalid(v2), .bus_rdata(d2), .host_we(host_we), .host_wa(host_wa), .events(events), .halted(halted), .pc_o(),
      .go_o(go), .ir_o(ir), .at_o(pc));      // three outputs that __main__.py adds to a copy, for the proof only
  assign kept = ^{host_we, host_wa};                          // so that the control without host_hit keeps them
endmodule
