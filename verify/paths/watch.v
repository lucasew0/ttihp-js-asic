// The two chips of cable.v with a window: which marked place of its program a byte-engine reaches, and what lies in its memory then
module watch_top (
    input  wire        clk, input wire hold_b, input wire rst_n,
    input  wire [7:0]  ui_a, ui_b, output wire [7:0] uo_a, uo_b,
    input  wire [11:0] net_a, net_b,
    input  wire [31:0] rate,
    input  wire [7:0]  stuck,
    input  wire [15:0] noise,
    input  wire [4:0]  spike,
    output wire [31:0] fights,
    input  wire [8:0]  mark0, mark1, mark2, mark3, mark4,       // addresses in the program
    output reg  [3:0]  at_a, at_b,                              // the mark reached last; bit 3 turns over each time
    output reg  [8:0]  r6_a, r6_b,                          // r6 there
    output wire [31:0] div_a, div_b,                            // the clocks to a tick of each bit-engine, eight bits
    input  wire [8:0]  peek, output wire [15:0] mem_a, mem_b
);
  wire [3:0] drive_a, drive_b, level;
  cable_top c (.clk(clk), .hold_b(hold_b), .rst_n(rst_n), .off(2'b00), .ui_a(ui_a), .ui_b(ui_b), .uo_a(uo_a), .uo_b(uo_b), .net_a(net_a), .net_b(net_b), .rate(rate),
               .stuck(stuck), .noise(noise), .spike(spike), .drive_a(drive_a), .drive_b(drive_b), .level(level), .fights(fights));
  assign div_a = {c.a.g_eng[3].u_eng.cfg_div_int[7:0], c.a.g_eng[2].u_eng.cfg_div_int[7:0], c.a.g_eng[1].u_eng.cfg_div_int[7:0], c.a.g_eng[0].u_eng.cfg_div_int[7:0]};
  assign div_b = {c.b.g_eng[3].u_eng.cfg_div_int[7:0], c.b.g_eng[2].u_eng.cfg_div_int[7:0], c.b.g_eng[1].u_eng.cfg_div_int[7:0], c.b.g_eng[0].u_eng.cfg_div_int[7:0]};
  assign mem_a = c.a.sram.mem[peek];
  assign mem_b = c.b.sram.mem[peek];

  function [3:0] which(input [8:0] pc);
    which = pc == mark0 ? 4'd0 : pc == mark1 ? 4'd1 : pc == mark2 ? 4'd2 : pc == mark3 ? 4'd3 : pc == mark4 ? 4'd4 : 4'd15;
  endfunction
  // An instruction has come: everything before it is done, also in the memory
  wire       new_a = c.a.u_be.state == c.a.u_be.S_FWAIT && c.a.u_be.bus_rvalid;
  wire       new_b = c.b.u_be.state == c.b.u_be.S_FWAIT && c.b.u_be.bus_rvalid;
  wire [3:0] mark_a = which(c.a.u_be.pc), mark_b = which(c.b.u_be.pc);
  always @(posedge clk) if (!rst_n) begin at_a <= 0; at_b <= 0; r6_a <= 0; r6_b <= 0; end else begin
    if (new_a && !mark_a[3])            begin at_a <= {~at_a[3], mark_a[2:0]}; r6_a <= c.a.u_be.r[6][8:0]; end
    if (new_b && !mark_b[3] && c.gate_b) begin at_b <= {~at_b[3], mark_b[2:0]}; r6_b <= c.b.u_be.r[6][8:0]; end
  end
endmodule
