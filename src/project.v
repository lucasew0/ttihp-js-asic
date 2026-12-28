/*
 * Copyright (c) 2026 BRAAVOS team
 * SPDX-License-Identifier: Apache-2.0
 *
 * BRAAVOS: dual-plane reprogrammable protocol emulator.
 * Top level: host SPI port, CSR bus, bit-program bank, 4 bit-engines, CRC units,
 * mailbox, pin crossbar, byte-engine and its SRAM. See docs/architecture.md.
 */
`default_nettype none

module tt_um_lucasew0_braavos (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  localparam [15:0] CHIP_ID = 16'hC401;   // BRAAVOS, architecture revision 1

  // ------------------------------------------------------------------
  // Reset and input synchronisers
  // ------------------------------------------------------------------
  reg rst_a, rst;
  always @(posedge clk) begin
    rst_a <= ~rst_n;
    rst   <= rst_a;
  end

  reg [7:0] ui_s1, ui_s2, uio_s1, uio_s2;
  always @(posedge clk) begin
    ui_s1  <= ui_in;  ui_s2  <= ui_s1;
    uio_s1 <= uio_in; uio_s2 <= uio_s1;
  end

  // ------------------------------------------------------------------
  // Host port
  // ------------------------------------------------------------------
  wire        h_req, h_we, h_spec;
  wire [15:0] h_addr, h_wdata;
  wire        h_miso;
  wire        bus_rvalid;
  wire [15:0] bus_rdata;
  reg         rd_by_be2;      // the read returning now was issued by the byte-engine
  reg         rd_by_f1, rd_by_f2;     // the same for the feeder

  braavos_host_spi u_host (
      .clk(clk), .rst(rst),
      .sck(ui_s2[7]), .csn(ui_s2[6]), .mosi(ui_s2[5]), .miso(h_miso),
      .bus_req(h_req), .bus_we(h_we), .bus_addr(h_addr), .bus_wdata(h_wdata), .bus_spec(h_spec),
      .bus_rvalid(bus_rvalid & ~rd_by_be2 & ~rd_by_f2), .bus_rdata(bus_rdata)
  );

  // ------------------------------------------------------------------
  // Byte-engine
  // ------------------------------------------------------------------
  wire        be_req, be_we;
  wire [15:0] be_addr, be_wdata;
`ifdef LEARN
  wire        lrn_req, lrn_mwe;                    // the learner wants the SRAM
  wire        be_gnt = be_req & ~h_req & ~(lrn_req & (be_addr[15:14] == 2'b00));   // host wins, then the learner
`else
  wire        be_gnt = be_req & ~h_req;           // host wins
`endif
  wire [7:0]  be_events;
  reg         be_run, be_rst_req, be_fast;
  wire        be_halted;
  wire [8:0]  be_pc;
  reg         sram_men, sram_wen, sram_by_be;
  reg  [8:0]  sram_addr;

  braavos_byte_engine u_be (
      .clk(clk), .rst(rst | be_rst_req), .run(be_run),
`ifdef AHEAD
      .fast(be_fast), .host_we(sram_wen & ~sram_by_be), .host_wa(sram_addr),
`endif
      .bus_req(be_req), .bus_we(be_we), .bus_addr(be_addr), .bus_wdata(be_wdata),
      .bus_gnt(be_gnt), .bus_rvalid(bus_rvalid & rd_by_be2), .bus_rdata(bus_rdata),
      .events(be_events), .halted(be_halted), .pc_o(be_pc)
  );

  // ------------------------------------------------------------------
  // Shared bus (one access per cycle, fixed 2-cycle read latency)
  // ------------------------------------------------------------------
  wire        f_req, f_we, f_done;                // the feeder takes only clocks that nobody else wants
  wire [15:0] f_addr, f_wdata, f_rdata;
  wire [35:0] f_head;                             // lookups: a received word is an address
  wire [3:0]  f_take, f_clear, f_put;
  wire        f_look;                             // a read of the memory beside the bus, before the learner's
  wire [8:0]  f_place;
  wire [3:0]  tx_keep, rx_keep, tx_undo, rx_undo;
  wire [11:0] tx_lvl, rx_lvl;
`ifndef FEED
  assign f_look = 1'b0; assign f_place = 9'd0; assign f_take = 4'd0; assign f_clear = 4'd0; assign f_put = 4'd0;
  assign f_req = 1'b0; assign f_we = 1'b0; assign f_done = 1'b0; assign f_addr = 16'd0; assign f_wdata = 16'd0; assign f_rdata = 16'd0;
`endif
  wire        b_req   = h_req | be_gnt | f_req;
  wire        b_we    = h_req ? h_we    : be_req ? be_we    : f_we;
  wire [15:0] b_addr  = h_req ? h_addr  : be_req ? be_addr  : f_addr;
  wire [15:0] b_wdata = h_req ? h_wdata : be_req ? be_wdata : f_wdata;
  wire        b_by_be = ~h_req & ~f_req;

  wire sel_sram = (b_addr[15:14] == 2'b00);
  wire sel_bank = (b_addr[15:14] == 2'b01);
  wire sel_csr  = (b_addr[15:14] == 2'b10);

  wire       csr_we = b_req & b_we  & sel_csr;
  wire       csr_re = b_req & ~b_we & sel_csr & ~(h_req & h_spec);   // side-effecting reads
  wire [7:0] ca     = b_addr[7:0];
  wire [3:0] pidx   = ca[3:0] - 4'd2;    // output pin select, CSR 0x82 + pin

  // ------------------------------------------------------------------
  // SRAM (inputs registered, as the macro requires)
  // ------------------------------------------------------------------
  reg  [15:0] sram_din;
  wire [15:0] sram_dout;

`ifdef LEARN
  wire        lrn_gnt = lrn_req & ~f_look & ~(h_req & (h_addr[15:14] == 2'b00));
  wire [8:0]  lrn_maddr;
  wire [15:0] lrn_mwd;
  reg         lrn_half;
  wire        m_men = (b_req & sel_sram) | lrn_gnt | f_look;
  wire        m_wen = lrn_gnt ? lrn_mwe : b_req & sel_sram & b_we;
  wire        m_own = b_by_be & ~lrn_gnt;
  wire [8:0]  m_addr = f_look ? f_place : lrn_gnt ? {lrn_maddr[8] | lrn_half, lrn_maddr[7:0]} : b_addr[8:0];
  wire [15:0] m_din = lrn_gnt ? lrn_mwd : b_wdata;
`else
  wire        m_men = (b_req & sel_sram) | f_look, m_wen = b_req & sel_sram & b_we, m_own = b_by_be;
  wire [8:0]  m_addr = f_look ? f_place : b_addr[8:0];
  wire [15:0] m_din = b_wdata;
`endif

  always @(posedge clk) begin
    if (rst) begin
      sram_men <= 1'b0; sram_wen <= 1'b0; sram_by_be <= 1'b0; sram_addr <= 9'd0; sram_din <= 16'd0;
    end else begin
      sram_men  <= m_men;
      sram_wen  <= m_wen;
      sram_by_be <= m_own;
      sram_addr <= m_addr;
      sram_din  <= m_din;
    end
  end

  RM_IHPSG13_1P_512x16_c2_bm_bist sram (
      .A_CLK      (clk),
      .A_MEN      (sram_men),
      .A_WEN      (sram_wen),
      .A_REN      (~sram_wen),
      .A_ADDR     (sram_addr),
      .A_DIN      (sram_din),
      .A_DLY      (1'b1),
      .A_DOUT     (sram_dout),
      .A_BM       (16'hFFFF),
      .A_BIST_CLK (1'b0),
      .A_BIST_EN  (1'b0),
      .A_BIST_MEN (1'b0),
      .A_BIST_WEN (1'b0),
      .A_BIST_REN (1'b0),
      .A_BIST_ADDR(9'd0),
      .A_BIST_DIN (16'd0),
      .A_BIST_BM  (16'd0)
  );

  // ------------------------------------------------------------------
  // Twins (CSR 0xBA): engines 1 and 3 can copy engines 0 and 2. The copy takes every write, start, program word,
  // guard, lookup and learned word meant for its original and hears the same wires, so the two must agree on every clock.
  // The first difference is kept; with HOLD the pair also stays in reset, which lets its pins go.
  // ------------------------------------------------------------------
`ifdef TWIN
  reg  [1:0]  tw_on, tw_hold, tw_bad, tw_new;
  reg  [2:0]  tw_why [0:1];
  wire [1:0]  tw_rst = tw_new | (tw_bad & tw_hold);
`else
  wire [1:0]  tw_on = 2'd0, tw_bad = 2'd0, tw_rst = 2'd0;
`endif
  wire [3:0]  e_as0 = {~tw_on[1], 1'b0, ~tw_on[0], 1'b0};          // bit 0 of the engine number each one answers to

  // ------------------------------------------------------------------
  // Bit-program stores: 32 x 16 per engine. The host reads a store back through the engine's
  // fetch port, so only while that engine is halted. The read address is registered, which keeps
  // the shared bus off the fetch and execute path; the data joins the read pipeline in its second stage.
  // ------------------------------------------------------------------
  wire [3:0]  e_running, e_run_s;
  wire [5:0]  e_pc    [0:3];
  wire [15:0] e_instr [0:3];
  reg  [6:0]  bank_raddr;
  reg         rd_bank1;
  always @(posedge clk) begin
    bank_raddr <= b_addr[6:0];
    rd_bank1   <= sel_bank;
  end
  genvar gs;
  generate
    for (gs = 0; gs < 4; gs = gs + 1) begin : g_store
      braavos_store u_store (
          .clk(clk), .we(b_req & b_we & sel_bank & (b_addr[13:7] == 7'd0) & (b_addr[6:5] == {gs[1], e_as0[gs]})),
          .waddr(b_addr[4:0]), .wdata(b_wdata),
          .raddr(e_run_s[gs] ? e_pc[gs][4:0] : bank_raddr[4:0]), .rdata(e_instr[gs])
      );
    end
  endgenerate

  // ------------------------------------------------------------------
  // Bit-engines
  // ------------------------------------------------------------------
  wire [15:0] e_rdata [0:3];
  wire [3:0]  e_out   [0:3];
  wire [3:0]  e_oe    [0:3];
  wire [3:0]  e_lout  [0:3];
  wire [3:0]  e_loe   [0:3];
  wire [3:0]  e_low   [0:3];
  wire [3:0]  e_loe0  [0:3];
  wire [19:0] e_isel  [0:3];
  wire [3:0]  e_lin   [0:3];
  wire [3:0]  tx_v, tx_b, rx_v, rx_b, ini_tx, ini_rx, e_irq, e_rxa, e_txs;
  reg  [3:0]  g_start, g_stop;
  wire [3:0]  sum_tx0, sum_tx1, sum_rx0, sum_rx1, txs_v, rxs_v;     // checksum bits from each CRC unit, and used ones

`ifdef LEARN
  wire [3:0]  lrn_pop;
  wire [10:0] lrn_word [0:3];
  wire        lrn_say, lrn_flush;
  wire [12:0] lrn_pred;
  reg  [1:0]  lrn_eng;
`endif
`ifdef GUARD
  reg  [3:0]  grd_on, grd_go;
`endif
  wire [3:0]  grd_m [0:3];           // lanes that have to let go

  // Input pins on the falling edge: what the synchronised inputs were half a clock earlier
  reg [7:0] ui_n, ui_h1, ui_h2, uio_n, uio_h1, uio_h2;
  always @(negedge clk) begin ui_n <= ui_in; uio_n <= uio_in; end
  always @(posedge clk) begin
    ui_h1  <= ui_n;  ui_h2  <= ui_h1;
    uio_h1 <= uio_n; uio_h2 <= uio_h1;
  end

  // Input sources for the lane crossbar
  wire [5:0]  uo_proto, uo_loop;      // the output-only pins, and the same as heard inside the chip
  wire [31:0] src_vec = {11'd0, ui_s2[4:0], 2'd0, uo_loop, uio_s2};
  wire [31:0] src_vec_h = {11'd0, ui_h2[4:0], 2'd0, uo_loop, uio_h2};
  wire [3:0]  e_lin_h [0:3];

  genvar ge;
  generate
    for (ge = 0; ge < 4; ge = ge + 1) begin : g_eng
      wire [1:0] me = {ge[1], e_as0[ge]};         // itself, or its original
      assign e_lin[ge] = { src_vec[e_isel[ge][19:15]], src_vec[e_isel[ge][14:10]],
                           src_vec[e_isel[ge][9:5]],   src_vec[e_isel[ge][4:0]] };
      assign e_lin_h[ge] = { src_vec_h[e_isel[ge][19:15]], src_vec_h[e_isel[ge][14:10]],
                             src_vec_h[e_isel[ge][9:5]],   src_vec_h[e_isel[ge][4:0]] };
`ifdef GUARD
      assign grd_m[ge] = {4{grd_on[me]}} & grd_l[me];
`else
      assign grd_m[ge] = 4'd0;
`endif
      assign e_loe[ge] = e_loe0[ge] & ~grd_m[ge];
      braavos_bit_engine u_eng (
          .clk(clk), .rst(rst | tw_rst[ge / 2]),
          .csr_we(csr_we & ~ca[7] & (ca[6:5] == me)),
          .csr_re(csr_re & ~ca[7] & (ca[6:5] == me)),
          .csr_addr(ca[4:0]), .csr_wdata(b_wdata), .csr_rdata(e_rdata[ge]),
          .g_start(g_start[me]
`ifdef GUARD
                   | grd_go[me]
`endif
                   ), .g_stop(g_stop[me]),
          .pc_o(e_pc[ge]), .running(e_running[ge]), .run_store(e_run_s[ge]), .instr(e_instr[ge]),
          .lane_in(e_lin[ge]), .lane_in_h(e_lin_h[ge]), .lane_out(e_out[ge]), .lane_oe(e_oe[ge]), .lane_low(e_low[ge]), .loop_out(e_lout[ge]), .loop_oe(e_loe0[ge]), .lane_in_sel(e_isel[ge]),
          .tx_crc_v(tx_v[ge]), .tx_crc_bit(tx_b[ge]), .rx_crc_v(rx_v[ge]), .rx_crc_bit(rx_b[ge]),
          .crc_init_tx(ini_tx[ge]), .crc_init_rx(ini_rx[ge]),
          .rx_head(f_head[9*ge +: 9]), .rx_take(f_take[me]), .tx_clear(f_clear[me]), .tx_put(f_put[me]), .tx_answer(bus_rdata),
          .tx_sum(sum_tx0[me] | sum_tx1[me]), .rx_sum(sum_rx0[me] | sum_rx1[me]), .tx_sum_v(txs_v[ge]), .rx_sum_v(rxs_v[ge]),
          .tx_keep(tx_keep[ge]), .rx_keep(rx_keep[ge]), .tx_undo(tx_undo[ge]), .rx_undo(rx_undo[ge]),
          .tx_level(tx_lvl[3*ge +: 3]), .rx_level(rx_lvl[3*ge +: 3]),
`ifdef LEARN
          .lrn_pop(lrn_pop[me]), .lrn_word(lrn_word[ge]), .lrn_push(lrn_say & (lrn_eng == me)),
          .lrn_flush(lrn_flush & (lrn_eng == me)), .lrn_wdata(lrn_pred[10:0]),
`endif
          .irq(e_irq[ge]), .rx_avail(e_rxa[ge]), .tx_space(e_txs[ge])
      );
    end
  endgenerate

`ifdef TWIN
  // Everything that leaves an engine is compared with what leaves its twin, all copies of the pins too. A register counts
  // when it is read, and is compared a clock later (rd_q1, tw_rd). The head of an empty queue doesn't count.
  wire [2:0]  tw_diff [0:1];
  reg  [1:0]  tw_rd_on;
  reg  [15:0] tw_rd, rd_q1;              // rd_q1: the read pipeline's first stage, below
  genvar gt;
  generate
    for (gt = 0; gt < 2; gt = gt + 1) begin : g_twin
      localparam A = 2 * gt, B = 2 * gt + 1;
      assign tw_diff[gt] = {
          tw_rd_on[gt] & (rd_q1 != tw_rd),
          {e_pc[A], e_running[A], e_irq[A], e_rxa[A], e_txs[A], tx_v[A], tx_v[A] & tx_b[A], rx_v[A], rx_v[A] & rx_b[A], ini_tx[A], ini_rx[A],
           txs_v[A], rxs_v[A], tx_keep[A], rx_keep[A], tx_undo[A], rx_undo[A], tx_lvl[3*A +: 3], rx_lvl[3*A +: 3], {9{e_rxa[A]}} & f_head[9*A +: 9]} !=
          {e_pc[B], e_running[B], e_irq[B], e_rxa[B], e_txs[B], tx_v[B], tx_v[B] & tx_b[B], rx_v[B], rx_v[B] & rx_b[B], ini_tx[B], ini_rx[B],
           txs_v[B], rxs_v[B], tx_keep[B], rx_keep[B], tx_undo[B], rx_undo[B], tx_lvl[3*B +: 3], rx_lvl[3*B +: 3], {9{e_rxa[B]}} & f_head[9*B +: 9]},
          {e_out[A], e_oe[A], e_low[A], e_lout[A], e_loe0[A], e_isel[A]} != {e_out[B], e_oe[B], e_low[B], e_lout[B], e_loe0[B], e_isel[B]}};
    end
  endgenerate
  integer ti;
  always @(posedge clk) begin
    tw_rd <= e_rdata[{ca[6], 1'b1}];
    tw_new <= 2'd0;
    for (ti = 0; ti < 2; ti = ti + 1) begin
      tw_rd_on[ti] <= ~rst & ~tw_new[ti] & b_req & ~b_we & sel_csr & (ca[7:5] == 2 * ti) & ~(ca[4:0] == 5'd13 & ~e_rxa[2 * ti]);
      if (rst | tw_new[ti]) begin
        tw_bad[ti] <= 1'b0;
        tw_why[ti] <= 3'd0;
      end else if (tw_on[ti] & ~tw_bad[ti] & (tw_diff[ti] != 3'd0)) begin
        tw_bad[ti] <= 1'b1;
        tw_why[ti] <= tw_diff[ti];
      end
    end
    if (rst) begin
      tw_on <= 2'd0; tw_hold <= 2'd0;
    end else if (csr_we && ca == 8'hBA) begin
      // a pair that was or becomes twins is reset: both start from the same state
      tw_on   <= b_wdata[1:0];
      tw_hold <= b_wdata[5:4];
      tw_new  <= b_wdata[1:0] | tw_on;
    end
  end
`endif

  // ------------------------------------------------------------------
  // Pin crossbar: 14 output pins (uio[7:0], uo[5:0]) pick an engine lane
  // ------------------------------------------------------------------
  reg  [4:0]  pinsel [0:13];
  wire [15:0] all_out  = {e_out[3], e_out[2], e_out[1], e_out[0]};
  wire [15:0] all_oe   = {e_oe[3],  e_oe[2],  e_oe[1],  e_oe[0]};
  wire [15:0] all_low  = {e_low[3], e_low[2], e_low[1], e_low[0]};
  wire [15:0] all_held = ~{grd_m[3], grd_m[2], grd_m[1], grd_m[0]};  // lanes no guard has taken off
  genvar gp;
  generate
    for (gp = 0; gp < 14; gp = gp + 1) begin : g_pin
      // Everything that stands still during a transfer comes first (which lane, enabled, guard), so
      // that a lane has only braavos_pick between its half-clock flops and the pin.
      wire [15:0] sel = {15'd0, pinsel[gp][4]} << pinsel[gp][3:0];
      if (gp < 8) begin : g_io
        braavos_pick u_out (.sel(sel),            .in(all_out), .y(uio_out[gp]));
        braavos_pick u_oe  (.sel(sel & all_held), .in(all_oe),  .y(uio_oe[gp]));
      end else begin : g_o
        // Output-only pins: a released (oe = 0) lane idles high, like a pulled-up wire
        wire low;
        braavos_pick u_low (.sel(sel & all_held), .in(all_low), .y(low));
        assign uo_proto[gp-8] = pinsel[gp][4] & ~low;
      end
    end
  endgenerate

  // The output-only pins as heard inside the chip
  generate
    for (gp = 8; gp < 14; gp = gp + 1) begin : g_loop
      assign uo_loop[gp-8] = pinsel[gp][4] & (~e_loe[pinsel[gp][3:2]][pinsel[gp][1:0]] | e_lout[pinsel[gp][3:2]][pinsel[gp][1:0]]);
    end
  endgenerate

  // ------------------------------------------------------------------
  // CRC units
  // ------------------------------------------------------------------
  wire [15:0] crc0_rdata, crc1_rdata;
  braavos_crc #(.SEARCH(0)) u_crc0 (.clk(clk), .rst(rst), .csr_we(csr_we & (ca[7:3] == 5'b10010)),
                      .csr_addr(ca[2:0]), .csr_wdata(b_wdata), .csr_rdata(crc0_rdata),
                      .tx_v(tx_v), .tx_bit(tx_b), .rx_v(rx_v), .rx_bit(rx_b),
                      .init_tx(ini_tx), .init_rx(ini_rx),
                      .tx_sum_v(txs_v), .rx_sum_v(rxs_v), .tx_sum(sum_tx0), .rx_sum(sum_rx0));
  braavos_crc u_crc1 (.clk(clk), .rst(rst), .csr_we(csr_we & (ca[7:3] == 5'b10100)),
                      .csr_addr(ca[2:0]), .csr_wdata(b_wdata), .csr_rdata(crc1_rdata),
                      .tx_v(tx_v), .tx_bit(tx_b), .rx_v(rx_v), .rx_bit(rx_b),
                      .init_tx(ini_tx), .init_rx(ini_rx),
                      .tx_sum_v(txs_v), .rx_sum_v(rxs_v), .tx_sum(sum_tx1), .rx_sum(sum_rx1));

`ifdef FEED
  // ------------------------------------------------------------------
  // Feeder: SRAM to and from the engines' queues, CSR 0xC0 to 0xCF
  // ------------------------------------------------------------------
  braavos_feeder u_feed (
      .clk(clk), .rst(rst),
      .csr_we(csr_we & (ca[7:4] == 4'hC)), .csr_addr(ca[3:0]), .csr_wdata(b_wdata), .csr_rdata(f_rdata),
      .tx_space(e_txs), .rx_avail(e_rxa),
      .tx_keep(tx_keep), .rx_keep(rx_keep), .tx_undo(tx_undo), .rx_undo(rx_undo), .tx_level(tx_lvl), .rx_level(rx_lvl),
      .rx_head(f_head), .look_free(~h_req & ~be_gnt), .look_req(f_look), .look_addr(f_place),
      .rx_take(f_take), .tx_clear(f_clear), .tx_put(f_put),
      .bus_req(f_req), .bus_we(f_we), .bus_addr(f_addr), .bus_wdata(f_wdata),
      .bus_free(~h_req & ~be_req
`ifdef LEARN
                & ~(lrn_req & (f_addr[15:14] == 2'b00))
`endif
                ), .bus_rvalid(bus_rvalid & rd_by_f2), .bus_rdata(bus_rdata), .done(f_done)
  );
`endif

`ifdef LEARN
  // ------------------------------------------------------------------
  // Learner (CSR 0xA8-0xAD): remembers a conversation word by word and says what followed.
  //   A8 mode {tap of engine n [15:12], half [8], minm [7:4], strict, speak, learn}
  //   A9 self {any mark, engine, voice, mark}   AA length of the trace
  //   AB write: a word from software {voice, mark, byte}; read: the prediction {valid, word}
  //   AC {busy, lost, ambiguous, best, mispredicts}   AD voice of engine n in bits 2n+1:2n
  // A tapped engine's received words {mark [10:8], byte} go to the learner instead of software.
  // ------------------------------------------------------------------
  reg         l_learn, l_speak, l_strict, l_start, l_any, l_note, l_lost, l_touched, l_lenwe;
  reg  [3:0]  l_minm, l_tap;
  reg  [1:0]  l_voice;
  reg  [2:0]  l_mark;
  reg  [7:0]  l_voices;
  reg  [12:0] l_noted;
  reg  [9:0]  l_lenwd;
  wire        l_ready, l_done, l_pv, l_amb, l_busy;
  wire [9:0]  l_len;
  wire [3:0]  l_best;
  wire [7:0]  l_mis;
  wire        l_own   = (lrn_pred[12:11] == l_voice) & (l_any | (lrn_pred[10:8] == l_mark));
  wire [3:0]  l_have  = l_tap & e_rxa;
  wire        l_on    = l_learn | l_speak;
  wire [1:0]  l_pick  = l_have[0] ? 2'd0 : l_have[1] ? 2'd1 : l_have[2] ? 2'd2 : 2'd3;
  wire        l_take  = ~l_note & (|l_have) & l_ready;
  wire        l_in    = l_on & l_ready & (l_note | (|l_have));
  wire [12:0] l_word  = l_note ? l_noted : {l_voices[2*l_pick +: 2], lrn_word[l_pick]};
  assign lrn_pop   = l_take ? (4'd1 << l_pick) : 4'd0;
  assign lrn_say   = l_done & l_speak & l_pv & l_own;
  assign lrn_flush = l_in & l_speak;                    // a prediction that was not used is stale now
  braavos_learn u_learn (
      .clk(clk), .rst(rst), .learn(l_learn), .speak(l_speak), .strict(l_strict), .minm(l_minm), .start(l_start),
      .half(lrn_half), .in_valid(l_in), .in_ready(l_ready), .in_word(l_word), .touched(l_touched),
      .len_we(l_lenwe), .len_wdata(l_lenwd), .len(l_len),
      .mem_req(lrn_req), .mem_gnt(lrn_gnt), .mem_we(lrn_mwe), .mem_addr(lrn_maddr), .mem_wdata(lrn_mwd), .mem_q(sram_dout),
      .done(l_done), .pred_valid(l_pv), .pred(lrn_pred), .pred_own(l_own), .best(l_best), .ambiguous(l_amb),
      .mispredicts(l_mis), .busy(l_busy));
  always @(posedge clk) begin
    l_start <= 1'b0; l_lenwe <= 1'b0;
    l_touched <= b_req & sel_sram & b_we & (b_addr[8] | ~lrn_half);
    if (rst) begin
      l_learn <= 1'b0; l_speak <= 1'b0; l_strict <= 1'b0; l_minm <= 4'd2; lrn_half <= 1'b0; l_tap <= 4'd0;
      l_any <= 1'b0; lrn_eng <= 2'd0; l_voice <= 2'd0; l_mark <= 3'd0; l_voices <= 8'd0;
      l_note <= 1'b0; l_noted <= 13'd0; l_lost <= 1'b0; l_lenwd <= 10'd0; l_start <= 1'b0;
    end else begin
      if (l_note & l_ready) l_note <= 1'b0;
      if (csr_we) case (ca)
        8'hA8: begin
          {l_tap, l_minm, l_strict, l_speak, l_learn} <= {b_wdata[15:12], b_wdata[7:4], b_wdata[2:0]};
          lrn_half <= b_wdata[8]; l_start <= b_wdata[1] & ~l_speak;
        end
        8'hA9: {l_any, lrn_eng, l_voice, l_mark} <= b_wdata[7:0];
        8'hAA: begin l_lenwe <= 1'b1; l_lenwd <= b_wdata[9:0]; end
        8'hAB: begin l_note <= 1'b1; l_noted <= b_wdata[12:0]; if (l_note & ~l_ready) l_lost <= 1'b1; end
        8'hAC: l_lost <= 1'b0;
        8'hAD: l_voices <= b_wdata[7:0];
        default: ;
      endcase
    end
  end
`endif

`ifdef GUARD
  // ------------------------------------------------------------------
  // Guards (CSR 0xB4-0xB7, one per engine): while a pin has a level, chosen lanes let go of their pins,
  // whatever the program does. The pin is read through the falling-edge inputs, 1.5 to 2.5 clocks from pin to pin.
  //   [4:0] input pin (as in LANEIN), [5] the level that means let go, [6] on, [7] stay so until this register
  //   is written, [8] restart a running engine when it happens, [15:12] lanes; reads give the state in [9]
  // ------------------------------------------------------------------
  reg  [8:0] grd [0:3];
  reg  [3:0] grd_l [0:3];
  wire [31:0] src_vec_g = {11'd0, ui_h1[4:0], 2'd0, uo_loop, uio_h1};
  integer gi;
  always @(posedge clk) begin
    grd_go <= 4'd0;
    for (gi = 0; gi < 4; gi = gi + 1) begin
      grd_on[gi] <= grd[gi][6] & ((src_vec_g[grd[gi][4:0]] == grd[gi][5]) | (grd[gi][7] & grd_on[gi]));
      grd_go[gi] <= grd[gi][6] & grd[gi][8] & (src_vec_g[grd[gi][4:0]] == grd[gi][5]) & ~grd_on[gi] & e_running[gi];
      if (csr_we && ca == {6'b101101, gi[1:0]}) begin
        grd[gi] <= b_wdata[8:0]; grd_l[gi] <= b_wdata[15:12]; grd_on[gi] <= 1'b0;
      end
      if (rst) begin grd[gi] <= 9'd0; grd_l[gi] <= 4'd0; grd_on[gi] <= 1'b0; end
    end
  end
`endif

  // ------------------------------------------------------------------
  // Mailbox: host <-> byte-engine
  // ------------------------------------------------------------------
  wire        mb_acc  = (ca == 8'hB0);
  wire        h2b_push = csr_we & mb_acc & ~b_by_be;
  wire        h2b_pop  = csr_re & mb_acc &  b_by_be;
  wire        b2h_push = csr_we & mb_acc &  b_by_be;
  wire        b2h_pop  = csr_re & mb_acc & ~b_by_be;
  wire [15:0] h2b_head, b2h_head;
  wire        h2b_empty, h2b_full, b2h_empty, b2h_full;
  wire [2:0]  h2b_lvl, b2h_lvl;
  braavos_fifo u_h2b (.clk(clk), .rst(rst), .push(h2b_push), .wdata(b_wdata), .pop(h2b_pop), .clear(1'b0),
                      .rdata(h2b_head), .empty(h2b_empty), .full(h2b_full), .level(h2b_lvl));
  braavos_fifo u_b2h (.clk(clk), .rst(rst), .push(b2h_push), .wdata(b_wdata), .pop(b2h_pop), .clear(1'b0),
                      .rdata(b2h_head), .empty(b2h_empty), .full(b2h_full), .level(b2h_lvl));
  reg host_irq;

  // ------------------------------------------------------------------
  // Global CSRs
  // ------------------------------------------------------------------
  reg [15:0] timer;
  integer    pi;
  always @(posedge clk) begin
    g_start <= 4'd0;
    g_stop  <= 4'd0;
    be_rst_req <= 1'b0;
    if (rst) begin
      for (pi = 0; pi < 14; pi = pi + 1) pinsel[pi] <= 5'd0;
      be_run   <= 1'b0;
      be_fast  <= 1'b0;
      host_irq <= 1'b0;
      timer    <= 16'd0;
    end else begin
      timer <= timer + 16'd1;
      if (be_halted) be_run <= 1'b0;
      if (csr_we) begin
        if (ca == 8'h80) begin
          g_start    <= b_wdata[3:0];
          g_stop     <= b_wdata[7:4];
          if (b_wdata[8])  be_run <= 1'b1;
          if (b_wdata[9])  be_run <= 1'b0;
          be_rst_req <= b_wdata[10];
          if (b_wdata[11]) be_fast <= 1'b1;
          if (b_wdata[12]) be_fast <= 1'b0;
        end
        if (ca >= 8'h82 && ca <= 8'h8F) pinsel[pidx] <= b_wdata[4:0];
        if (ca == 8'hB2) host_irq <= b_wdata[0];
        if (ca == 8'hB8) timer <= b_wdata;
      end
    end
  end

  wire [3:0] eng_run = e_running;

  reg [15:0] csr_rd;
  always @* begin
    csr_rd = 16'd0;
    if (!ca[7]) csr_rd = e_rdata[ca[6:5]];
    else if (ca == 8'h80) csr_rd = {7'd0, be_run, 4'd0, eng_run};
    else if (ca == 8'h81) csr_rd = CHIP_ID;
    else if (ca >= 8'h82 && ca <= 8'h8F) csr_rd = {11'd0, pinsel[pidx]};
    else if (ca[7:3] == 5'b10010) csr_rd = crc0_rdata;
    else if (ca[7:3] == 5'b10100) csr_rd = crc1_rdata;
`ifdef LEARN
    else if (ca == 8'hAA) csr_rd = {6'd0, l_len};
    else if (ca == 8'hAB) csr_rd = {l_pv & ~l_busy, 2'd0, lrn_pred};
    else if (ca == 8'hAC) csr_rd = {1'b0, l_busy, l_lost, l_amb, l_best, l_mis};
`endif
`ifdef GUARD
    else if (ca[7:2] == 6'b101101) csr_rd = {grd_l[ca[1:0]], 2'd0, grd_on[ca[1:0]], grd[ca[1:0]]};
`endif
    else if (ca == 8'hB0) csr_rd = b_by_be ? h2b_head : b2h_head;
    else if (ca == 8'hB1) csr_rd = {8'd0, ~b2h_empty, ~h2b_empty, b2h_lvl, h2b_lvl};
    else if (ca == 8'hB2) csr_rd = {15'd0, host_irq};
    else if (ca == 8'hB3) csr_rd = {6'd0, be_run, be_pc};
    else if (ca == 8'hB8) csr_rd = timer;
`ifdef TWIN
    else if (ca == 8'hBA) csr_rd = {tw_why[1], tw_why[0], tw_bad, 2'd0, tw_hold, 2'd0, tw_on};
`endif
    else if (ca[7:4] == 4'hC) csr_rd = f_rdata;
  end

  // Read pipeline: data returns two cycles after the request
  reg        rd1, rd2, rd_sram1, rd_sram2, rd_by_be1;
`ifdef TWIN
  reg [15:0] rd_q2;
`else
  reg [15:0] rd_q1, rd_q2;
`endif
  always @(posedge clk) begin
    if (rst) begin
      rd1 <= 1'b0; rd2 <= 1'b0; rd_sram1 <= 1'b0; rd_sram2 <= 1'b0;
      rd_by_be1 <= 1'b0; rd_by_be2 <= 1'b0; rd_by_f1 <= 1'b0; rd_by_f2 <= 1'b0; rd_q1 <= 16'd0; rd_q2 <= 16'd0;
    end else begin
      rd1 <= (b_req & ~b_we) | f_look; rd2 <= rd1;
      rd_sram1 <= sel_sram | f_look; rd_sram2 <= rd_sram1;
      rd_by_be1 <= b_by_be & ~f_look; rd_by_be2 <= rd_by_be1;
      rd_by_f1 <= f_req | f_look; rd_by_f2 <= rd_by_f1;
      rd_q1 <= csr_rd;
      rd_q2 <= rd_bank1 ? e_instr[bank_raddr[6:5]] : rd_q1;
    end
  end
  assign bus_rvalid = rd2;
  assign bus_rdata  = rd_sram2 ? sram_dout : rd_q2;

  // ------------------------------------------------------------------
  // Byte-engine events: [3:0] RX data available per engine, [4] any TX space,
  // [5] mailbox from host, [6] any bit-engine IRQ or a feeder channel done, [7] timer wrap
  // ------------------------------------------------------------------
  assign be_events = {timer == 16'hFFFF, (|e_irq) | (|tw_bad) | f_done, ~h2b_empty, |e_txs, e_rxa};

  // ------------------------------------------------------------------
  // Outputs
  // ------------------------------------------------------------------
  assign uo_out = {h_miso, host_irq, uo_proto};

`ifndef AHEAD
  wire _unused_a = &{be_fast, sram_by_be};
`endif
  wire _unused = &{ena, ui_s2[4:0], h2b_full, b2h_full, 1'b0};

endmodule
