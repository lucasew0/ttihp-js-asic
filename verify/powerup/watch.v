// Sits beside the chip in the simulator and calls unwritten() whenever something is used that nobody has written since the power came on. The chip itself is not changed.
module powerup_watch (
    input clk, rst, men, wen, by_be, input [8:0] addr, input [2:0] phase, input [8:0] be_pc,
    input bank_we, input [6:0] bank_addr, input [3:0] running, input [23:0] pcs,
    input pop, input [7:0] port, input [3:0] waiting, input mail
);
  import "DPI-C" function void unwritten(input int what, input int addr, input int pc);
  reg [511:0] ram = 0; reg [127:0] bank = 0;
  reg begun = 0;                                       // nothing counts before the first reset has come through
  integer e;
  wire [8:0] at = phase <= 3'd1 ? be_pc : be_pc - 9'd1;   // the instruction that reads: the counter is one further then
  wire on = begun & ~rst;
  always @(posedge clk) begin
    if (rst) begun <= 1'b1;
    if (men & wen) ram[addr] <= 1'b1;
    if (men & ~wen & ~ram[addr] & on) unwritten(by_be ? (phase <= 3'd1 ? 0 : 1) : 2, {23'd0, addr}, by_be ? {23'd0, at} : 0);
    if (bank_we) bank[bank_addr] <= 1'b1;
    for (e = 0; e < 4; e = e + 1)
      if (running[e] & on & ~bank[{e[1:0], pcs[6*e +: 5]}]) unwritten(3, e, {27'd0, pcs[6*e +: 5]});
    if (on & pop & (port[7] ? port == 8'hB0 & ~mail : port[4:0] == 5'd13 & ~waiting[port[6:5]])) unwritten(4, {24'd0, port}, {23'd0, at});
  end
endmodule
bind tt_um_lucasew0_braavos powerup_watch u_powerup_watch (
    .clk(clk), .rst(rst), .men(sram_men), .wen(sram_wen), .by_be(rd_by_be1), .addr(sram_addr), .phase(u_be.state), .be_pc(be_pc),
    .bank_we(b_req & b_we & sel_bank & (b_addr[13:7] == 7'd0)), .bank_addr(b_addr[6:0]), .running(e_running),
    .pcs({e_pc[3], e_pc[2], e_pc[1], e_pc[0]}), .pop(csr_re & b_by_be), .port(ca), .waiting(e_rxa), .mail(~h2b_empty));
