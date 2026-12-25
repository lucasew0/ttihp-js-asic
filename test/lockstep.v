// Lockstep: this design against v0.1-baseline (modules renamed base_*), same random pins and host traffic,
// lab registers never written. Every output must match on every clock.
`timescale 1ns/1ps
`default_nettype none
module lockstep;
  reg clk = 0; always #8 clk = ~clk;
  reg rst_n = 0; reg [7:0] ui = 8'h40, uio = 0; wire [7:0] ao, bo, aio, bio, aoe, boe;
  wire [7:0] ain = (aio & aoe) | (uio & ~aoe);
  tt_um_lucasew0_braavos a (.ui_in(ui), .uo_out(ao), .uio_in(ain), .uio_out(aio), .uio_oe(aoe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  base_top b (.ui_in(ui), .uo_out(bo), .uio_in(ain), .uio_out(bio), .uio_oe(boe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  // state inside as well: program counters, lane values, FIFO levels, byte-engine
  wire [95:0] as = {a.e_pc[0], a.e_pc[1], a.e_pc[2], a.e_pc[3], a.e_running, a.be_pc, a.tx_v, a.rx_v, a.e_rxa, a.e_txs,
                    a.u_be.state, a.bus_rdata, a.g_eng[0].u_eng.lane_val, a.g_eng[1].u_eng.lane_val};
  wire [95:0] bs = {b.e_pc[0], b.e_pc[1], b.e_pc[2], b.e_pc[3], b.e_running, b.be_pc, b.tx_v, b.rx_v, b.e_rxa, b.e_txs,
                    b.u_be.state, b.bus_rdata, b.g_eng[0].u_eng.lane_val, b.g_eng[1].u_eng.lane_val};
  integer seed, n, i, k, bad = 0, clocks = 0, moves = 0; reg [7:0] last = 0;
  always @(negedge clk) begin
    // Self-modified code can still reach the new addresses, where the two differ by design: stop there
    if (rst_n && a.b_req && (a.sel_lab || (a.sel_csr && a.ca[7:5] == 3'b110))) begin
      $display("seed %0d reached a lab address", n); finish_up; end
    if (rst_n) begin
      clocks = clocks + 1;
      if ({ao, aio, aoe, as} !== {bo, bio, boe, bs}) begin bad = bad + 1; if (bad < 5) $display("MISMATCH %0t %h %h", $time, {ao,aio,aoe,as}, {bo,bio,boe,bs}); end
      if (aio !== last) moves = moves + 1; last = aio;
    end
    if (($random(seed) & 7) == 0) begin uio = $random(seed); ui[4:0] = $random(seed); end
  end
  task bits(input [31:0] v, input integer w); for (k = w - 1; k >= 0; k = k - 1) begin
    @(negedge clk) ui[5] = v[k]; repeat (3) @(negedge clk); ui[7] = 1; repeat (4) @(negedge clk); ui[7] = 0; end endtask
  task open(input [7:0] c, input [15:0] ad); begin @(negedge clk) ui[6] = 0; repeat (4) @(negedge clk); bits(c, 8); bits(ad, 16); end endtask
  task close; begin repeat (4) @(negedge clk); ui[6] = 1; repeat (6) @(negedge clk); end endtask
  function [15:0] addr(input integer r); begin
    case (r & 3) 0: addr = {7'd0, r[12:4]}; 1: addr = 16'h4000 | r[10:4];
      default: begin addr = 16'h8000 | r[11:4]; if (r[11:9] == 3'b110) addr[6] = 0; end endcase end endfunction
  task finish_up; begin
    $display("seed %0d: %0d clocks, %0d pin changes, %0d mismatches", n, clocks, moves, bad); $finish; end endtask
  reg [15:0] w;
  initial begin
    if (!$value$plusargs("seed=%d", seed)) seed = 1;
    n = seed; repeat (10) @(negedge clk); rst_n = 1;
    open(8'h02, 0);      for (i = 0; i < 512; i = i + 1) begin w = $random(seed); if (w[15:12] == 15) w[0] = 0;
      if (w[15:13] == 2) w[8:6] = 0;                       // loads and stores stay below the trace memory
      if (w[15:13] == 3 && w[7:5] == 6) w[6] = 0;          // and ports away from the lab
      bits(w, 16); end close;
    open(8'h02, 16'h4000); for (i = 0; i < 128; i = i + 1) begin w = $random(seed); if (w[15:13] == 1 || w[15:13] >= 5) w[15:13] = $random(seed) & 4 ? 2 : 4;   // few that stall
      bits(w, 16); end close;
    for (i = 0; i < 4; i = i + 1) begin   // small dividers, random lanes, so that something moves
      open(8'h02, 16'h8000 + 32 * i + 1); bits(0, 16); bits(16'h001F, 16); bits(1 + ($random(seed) & 7), 16); bits($random(seed), 16);
      bits($random(seed), 16); bits($random(seed), 16); bits($random(seed), 16); bits($random(seed), 16); bits($random(seed), 16); close; end
    open(8'h02, 16'h8082); for (i = 0; i < 14; i = i + 1) bits(16'h10 | ($random(seed) & 15), 16); close;
    open(8'h02, 16'h8080); bits(16'h010F, 16); close;
    for (i = 0; i < 180; i = i + 1) begin
      w = addr($random(seed) >>> 3);
      if ($random(seed) & 1) begin open(8'h03, w); bits(0, 8); bits(0, 16); end
      else begin open(8'h02, w); bits($random(seed), 16); end
      close;
      if ((i & 15) == 0) begin open(8'h02, 16'h8080); bits(16'h010F, 16); close; end
    end
    finish_up;
  end
endmodule
