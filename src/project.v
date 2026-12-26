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

  braavos_host_spi u_host (
      .clk(clk), .rst(rst),
      .sck(ui_s2[7]), .csn(ui_s2[6]), .mosi(ui_s2[5]), .miso(h_miso),
      .bus_req(h_req), .bus_we(h_we), .bus_addr(h_addr), .bus_wdata(h_wdata), .bus_spec(h_spec),
      .bus_rvalid(bus_rvalid & ~rd_by_be2), .bus_rdata(bus_rdata)
  );

  // ------------------------------------------------------------------
  // Byte-engine
  // ------------------------------------------------------------------
  wire        be_req, be_we;
  wire [15:0] be_addr, be_wdata;
  wire        lrn_req, lrn_mwe;                    // the learner wants the SRAM
  wire        be_gnt = be_req & ~h_req & ~(lrn_req & (be_addr[15:14] == 2'b00));   // host wins, then the learner
  wire [7:0]  be_events;
  reg         be_run, be_rst_req;
  wire        be_halted;
  wire [8:0]  be_pc;

  braavos_byte_engine u_be (
      .clk(clk), .rst(rst | be_rst_req), .run(be_run),
      .bus_req(be_req), .bus_we(be_we), .bus_addr(be_addr), .bus_wdata(be_wdata),
      .bus_gnt(be_gnt), .bus_rvalid(bus_rvalid & rd_by_be2), .bus_rdata(bus_rdata),
      .events(be_events), .halted(be_halted), .pc_o(be_pc)
  );

  // ------------------------------------------------------------------
  // Shared bus (one access per cycle, fixed 2-cycle read latency)
  // ------------------------------------------------------------------
  wire        b_req   = h_req | be_gnt;
  wire        b_we    = h_req ? h_we    : be_we;
  wire [15:0] b_addr  = h_req ? h_addr  : be_addr;
  wire [15:0] b_wdata = h_req ? h_wdata : be_wdata;
  wire        b_by_be = ~h_req;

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
  wire        lrn_gnt = lrn_req & ~(h_req & (h_addr[15:14] == 2'b00));
  wire [8:0]  lrn_maddr;
  wire [15:0] lrn_mwd;
  reg         lrn_half;
  reg         sram_men, sram_wen;
  reg  [8:0]  sram_addr;
  reg  [15:0] sram_din;
  wire [15:0] sram_dout;

  always @(posedge clk) begin
    if (rst) begin
      sram_men <= 1'b0; sram_wen <= 1'b0; sram_addr <= 9'd0; sram_din <= 16'd0;
    end else begin
      sram_men  <= (b_req & sel_sram) | lrn_gnt;
      sram_wen  <= lrn_gnt ? lrn_mwe : b_req & sel_sram & b_we;
      sram_addr <= lrn_gnt ? {lrn_maddr[8] | lrn_half, lrn_maddr[7:0]} : b_addr[8:0];
      sram_din  <= lrn_gnt ? lrn_mwd : b_wdata;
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
  // Bit-program stores: 32 x 16 per engine. The host reads a store back through the engine's
  // fetch port, so only while that engine is halted. The read address is registered, which keeps
  // the shared bus off the fetch and execute path; the data joins the read pipeline in its second stage.
  // Words 32 to 63 of a long program are in the neighbour engine's store, which must be halted. The
  // long-program bit alone lends the store, a static signal, because this path is a slow one.
  // ------------------------------------------------------------------
  wire [3:0]  e_running;
  wire [5:0]  e_pc    [0:3];
  wire [15:0] e_instr [0:3];
  wire [3:0]  e_long;
  reg  [6:0]  bank_raddr;
  reg         rd_bank1;
  always @(posedge clk) begin
    bank_raddr <= b_addr[6:0];
    rd_bank1   <= sel_bank;
  end
  wire [15:0] s_rdata [0:3];
  genvar gs;
  generate
    for (gs = 0; gs < 4; gs = gs + 1) begin : g_store
      localparam NB = gs ^ 1;    // neighbour: engines 0 and 1, 2 and 3
      braavos_store u_store (
          .clk(clk), .we(b_req & b_we & sel_bank & (b_addr[13:7] == 7'd0) & (b_addr[6:5] == gs)),
          .waddr(b_addr[4:0]), .wdata(b_wdata),
          .raddr(e_long[NB] ? e_pc[NB][4:0] : e_running[gs] ? e_pc[gs][4:0] : bank_raddr[4:0]), .rdata(s_rdata[gs])
      );
      assign e_instr[gs] = (e_long[gs] & e_pc[gs][5]) ? s_rdata[NB] : s_rdata[gs];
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
  wire [19:0] e_isel  [0:3];
  wire [3:0]  e_lin   [0:3];
  wire [3:0]  tx_v, tx_b, rx_v, rx_b, ini_tx, ini_rx, e_irq, e_rxa, e_txs;
  reg  [3:0]  g_start, g_stop;

  reg [15:0] timer;

  wire [3:0]  lrn_pop;
  wire [10:0] lrn_word [0:3];
  wire        lrn_say, lrn_flush;
  wire [12:0] lrn_pred;
  reg  [1:0]  lrn_eng;

  // Input pins on the falling edge: what the synchronised inputs were half a clock earlier
  reg [7:0] ui_n, ui_h1, ui_h2, uio_n, uio_h1, uio_h2;
  always @(negedge clk) begin ui_n <= ui_in; uio_n <= uio_in; end
  always @(posedge clk) begin
    ui_h1  <= ui_n;  ui_h2  <= ui_h1;
    uio_h1 <= uio_n; uio_h2 <= uio_h1;
  end

  // Input sources for the lane crossbar
  wire [5:0]  uo_proto, uo_loop;      // the output-only pins, and the same as heard inside the chip
  // 0-7 uio, 8-13 uo loopback, 16-20 ui, 21-24 logic cells, 25-28 signal flags, 31 always 0
  reg  [3:0]  cell_q;
  reg  [3:0]  sig;
  wire [3:0]  sig_set [0:3];
  wire [3:0]  sig_clr [0:3];
  wire [31:0] src_vec = {3'd0, sig, cell_q, ui_s2[4:0], 2'd0, uo_loop, uio_s2};
  wire [31:0] src_vec_h = {3'd0, sig, cell_q, ui_h2[4:0], 2'd0, uo_loop, uio_h2};
  wire [3:0]  e_lin_h [0:3];

  genvar ge;
  generate
    for (ge = 0; ge < 4; ge = ge + 1) begin : g_eng
      assign e_lin[ge] = { src_vec[e_isel[ge][19:15]], src_vec[e_isel[ge][14:10]],
                           src_vec[e_isel[ge][9:5]],   src_vec[e_isel[ge][4:0]] };
      assign e_lin_h[ge] = { src_vec_h[e_isel[ge][19:15]], src_vec_h[e_isel[ge][14:10]],
                             src_vec_h[e_isel[ge][9:5]],   src_vec_h[e_isel[ge][4:0]] };
      braavos_bit_engine u_eng (
          .clk(clk), .rst(rst),
          .csr_we(csr_we & ~ca[7] & (ca[6:5] == ge)),
          .csr_re(csr_re & ~ca[7] & (ca[6:5] == ge)),
          .csr_addr(ca[4:0]), .csr_wdata(b_wdata), .csr_rdata(e_rdata[ge]),
          .late_addr(bank_raddr[1:0]), .late_rdata(late_rdata[ge]),
          .g_start(g_start[ge]), .g_stop(g_stop[ge]),
          .pc_o(e_pc[ge]), .running(e_running[ge]), .long_prog(e_long[ge]), .instr(e_instr[ge]),
          .timer_lo(timer[7:0]),
          .sig(sig), .sig_set(sig_set[ge]), .sig_clr(sig_clr[ge]),
          .lane_in(e_lin[ge]), .lane_in_h(e_lin_h[ge]), .lane_out(e_out[ge]), .lane_oe(e_oe[ge]), .loop_out(e_lout[ge]), .loop_oe(e_loe[ge]), .lane_in_sel(e_isel[ge]),
          .tx_crc_v(tx_v[ge]), .tx_crc_bit(tx_b[ge]), .rx_crc_v(rx_v[ge]), .rx_crc_bit(rx_b[ge]),
          .crc_init_tx(ini_tx[ge]), .crc_init_rx(ini_rx[ge]),
          .lrn_pop(lrn_pop[ge]), .lrn_word(lrn_word[ge]), .lrn_push(lrn_say & (lrn_eng == ge)),
          .lrn_flush(lrn_flush & (lrn_eng == ge)), .lrn_wdata(lrn_pred[10:0]),
          .irq(e_irq[ge]), .rx_avail(e_rxa[ge]), .tx_space(e_txs[ge])
      );
    end
  endgenerate

  // ------------------------------------------------------------------
  // Pin crossbar: 14 output pins (uio[7:0], uo[5:0]) pick an engine lane
  // ------------------------------------------------------------------
  reg  [5:0]  pinsel [0:13];     // [5] logic cell [1:0] instead of a lane
  wire [13:0] p_out, p_oe;
  genvar gp;
  generate
    for (gp = 0; gp < 14; gp = gp + 1) begin : g_pin
      wire [1:0] pe = pinsel[gp][3:2];
      wire [1:0] pl = pinsel[gp][1:0];
      wire       en = pinsel[gp][4];
      wire       ce = pinsel[gp][5];
      assign p_out[gp] = ce ? cell_q[pl] : en & e_out[pe][pl];
      assign p_oe[gp]  = ce ? en : en & e_oe[pe][pl];
    end
  endgenerate

  // ------------------------------------------------------------------
  // Signal flags: set and cleared by the engines or the CSR bus; setting wins
  // ------------------------------------------------------------------
  wire sig_csr = csr_we && (ca == 8'hB9);
  always @(posedge clk) begin
    if (rst) sig <= 4'd0;
    else sig <= (sig & ~(sig_clr[0] | sig_clr[1] | sig_clr[2] | sig_clr[3] | (sig_csr ? b_wdata[7:4] : 4'd0)))
                | sig_set[0] | sig_set[1] | sig_set[2] | sig_set[3] | (sig_csr ? b_wdata[3:0] : 4'd0);
  end

  // ------------------------------------------------------------------
  // Logic cells: a 4-input table over two selected sources, one of them a clock ago, and the
  // cell's own output, so a cell can be a gate, an edge detector or a one-bit state machine.
  //   0xE0+2n table   0xE1+2n [4:0] source A, [9:5] source B, [10] input 2 is A (0) or B (1) a clock ago
  // Table index: {own output, delayed input, B, A}
  // ------------------------------------------------------------------
  reg  [15:0] cell_lut [0:3];
  reg  [10:0] cell_cfg [0:3];
  genvar gc;
  generate
    for (gc = 0; gc < 4; gc = gc + 1) begin : g_cell
      wire a = src_vec[cell_cfg[gc][4:0]];
      wire b = src_vec[cell_cfg[gc][9:5]];
      reg  d;
      always @(posedge clk) begin
        d <= cell_cfg[gc][10] ? b : a;
        if (rst) begin
          cell_q[gc] <= 1'b0; cell_lut[gc] <= 16'd0; cell_cfg[gc] <= 11'd0;
        end else begin
          cell_q[gc] <= cell_lut[gc][{cell_q[gc], d, b, a}];
          if (csr_we && ca == 8'hE0 + 2*gc) cell_lut[gc] <= b_wdata;
          if (csr_we && ca == 8'hE1 + 2*gc) cell_cfg[gc] <= b_wdata[10:0];
        end
      end
    end
  endgenerate

  assign uio_out  = p_out[7:0];
  assign uio_oe   = p_oe[7:0];
  // Output-only pins: a released (oe = 0) lane idles high, like a pulled-up wire
  generate
    for (gp = 8; gp < 14; gp = gp + 1) begin : g_loop
      assign uo_loop[gp-8] = pinsel[gp][5] ? pinsel[gp][4] & cell_q[pinsel[gp][1:0]] : pinsel[gp][4] & (~e_loe[pinsel[gp][3:2]][pinsel[gp][1:0]] | e_lout[pinsel[gp][3:2]][pinsel[gp][1:0]]);
    end
  endgenerate
  assign uo_proto = (p_out[13:8] & p_oe[13:8]) | (~p_oe[13:8] & {pinsel[13][4], pinsel[12][4],
                     pinsel[11][4], pinsel[10][4], pinsel[9][4], pinsel[8][4]});

  // ------------------------------------------------------------------
  // CRC units
  // ------------------------------------------------------------------
  wire [15:0] crc0_rdata, crc1_rdata;
  braavos_crc u_crc0 (.clk(clk), .rst(rst), .csr_we(csr_we & (ca[7:3] == 5'b10010)),
                      .csr_addr(ca[2:0]), .csr_wdata(b_wdata), .csr_rdata(crc0_rdata),
                      .tx_v(tx_v), .tx_bit(tx_b), .rx_v(rx_v), .rx_bit(rx_b),
                      .init_tx(ini_tx), .init_rx(ini_rx));
  braavos_crc u_crc1 (.clk(clk), .rst(rst), .csr_we(csr_we & (ca[7:3] == 5'b10100)),
                      .csr_addr(ca[2:0]), .csr_wdata(b_wdata), .csr_rdata(crc1_rdata),
                      .tx_v(tx_v), .tx_bit(tx_b), .rx_v(rx_v), .rx_bit(rx_b),
                      .init_tx(ini_tx), .init_rx(ini_rx));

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
  braavos_fifo u_h2b (.clk(clk), .rst(rst), .push(h2b_push), .wdata(b_wdata), .pop(h2b_pop),
                      .rdata(h2b_head), .empty(h2b_empty), .full(h2b_full), .level(h2b_lvl));
  braavos_fifo u_b2h (.clk(clk), .rst(rst), .push(b2h_push), .wdata(b_wdata), .pop(b2h_pop),
                      .rdata(b2h_head), .empty(b2h_empty), .full(b2h_full), .level(b2h_lvl));
  reg host_irq;

  // ------------------------------------------------------------------
  // Global CSRs
  // ------------------------------------------------------------------
  integer    pi;
  always @(posedge clk) begin
    g_start <= 4'd0;
    g_stop  <= 4'd0;
    be_rst_req <= 1'b0;
    if (rst) begin
      for (pi = 0; pi < 14; pi = pi + 1) pinsel[pi] <= 6'd0;
      be_run   <= 1'b0;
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
        end
        if (ca >= 8'h82 && ca <= 8'h8F) pinsel[pidx] <= b_wdata[5:0];
        if (ca == 8'hB2) host_irq <= b_wdata[0];
        if (ca == 8'hB8) timer <= b_wdata;
      end
    end
  end

  wire [3:0] eng_run = e_running;

  reg [15:0] csr_rd;
  always @* begin
    csr_rd = 16'd0;
    if (ca == 8'h80) csr_rd = {7'd0, be_run, 4'd0, eng_run};
    else if (ca == 8'h81) csr_rd = CHIP_ID;
    else if (ca >= 8'h82 && ca <= 8'h8F) csr_rd = {10'd0, pinsel[pidx]};
    else if (ca[7:3] == 5'b10010) csr_rd = crc0_rdata;
    else if (ca[7:3] == 5'b10100) csr_rd = crc1_rdata;
    else if (ca == 8'hAA) csr_rd = {6'd0, l_len};
    else if (ca == 8'hAB) csr_rd = {l_pv & ~l_busy, 2'd0, lrn_pred};
    else if (ca == 8'hAC) csr_rd = {1'b0, l_busy, l_lost, l_amb, l_best, l_mis};
    else if (ca == 8'hB0) csr_rd = b_by_be ? h2b_head : b2h_head;
    else if (ca == 8'hB1) csr_rd = {8'd0, ~b2h_empty, ~h2b_empty, b2h_lvl, h2b_lvl};
    else if (ca == 8'hB2) csr_rd = {15'd0, host_irq};
    else if (ca == 8'hB3) csr_rd = {6'd0, be_run, be_pc};
    else if (ca == 8'hB8) csr_rd = timer;
    else if (ca == 8'hB9) csr_rd = {8'd0, cell_q, sig};
  end

  // Read pipeline: data returns two cycles after the request. Each engine has its own first stage, so
  // that the address does not have to reach every engine and the data come back in one clock.
  wire [15:0] late_rdata [0:3];
  wire [15:0] cell_rdata = bank_raddr[0] ? {5'd0, cell_cfg[bank_raddr[2:1]]} : cell_lut[bank_raddr[2:1]];
  reg        rd_late1, rd_cell1, rd_glob1;
  reg [15:0] rd_e1 [0:3];
  integer    re;
  always @(posedge clk) begin
    rd_late1 <= sel_csr && !ca[7] && (ca[4:0] >= 5'd26) && (ca[4:0] <= 5'd29);
    rd_cell1 <= sel_csr && (ca[7:3] == 5'b11100);
    rd_glob1 <= ca[7];
    for (re = 0; re < 4; re = re + 1) rd_e1[re] <= rst ? 16'd0 : e_rdata[re];
  end
  reg        rd1, rd2, rd_sram1, rd_sram2, rd_by_be1;
  reg [15:0] rd_q1, rd_q2;
  always @(posedge clk) begin
    if (rst) begin
      rd1 <= 1'b0; rd2 <= 1'b0; rd_sram1 <= 1'b0; rd_sram2 <= 1'b0;
      rd_by_be1 <= 1'b0; rd_by_be2 <= 1'b0; rd_q1 <= 16'd0; rd_q2 <= 16'd0;
    end else begin
      rd1 <= b_req & ~b_we; rd2 <= rd1;
      rd_sram1 <= sel_sram; rd_sram2 <= rd_sram1;
      rd_by_be1 <= b_by_be; rd_by_be2 <= rd_by_be1;
      rd_q1 <= csr_rd;
      rd_q2 <= rd_bank1 ? s_rdata[bank_raddr[6:5]] : rd_late1 ? late_rdata[bank_raddr[6:5]] :
               rd_cell1 ? cell_rdata : rd_glob1 ? rd_q1 : rd_e1[bank_raddr[6:5]];
    end
  end
  assign bus_rvalid = rd2;
  assign bus_rdata  = rd_sram2 ? sram_dout : rd_q2;

  // ------------------------------------------------------------------
  // Byte-engine events: [3:0] RX data available per engine, [4] any TX space,
  // [5] mailbox from host, [6] any bit-engine IRQ, [7] timer wrap
  // ------------------------------------------------------------------
  assign be_events = {timer == 16'hFFFF, |e_irq, ~h2b_empty, |e_txs, e_rxa};

  // ------------------------------------------------------------------
  // Outputs
  // ------------------------------------------------------------------
  assign uo_out = {h_miso, host_irq, uo_proto};

  wire _unused = &{ena, ui_s2[4:0], h2b_full, b2h_full, 1'b0};

endmodule
