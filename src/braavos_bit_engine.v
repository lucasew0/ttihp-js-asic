/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS bit-engine: cycle-exact wire sequencer with line coding, open-drain
 * collision detection, a 4-slot reflex table and divider re-phasing (clock recovery).
 * See docs/architecture.md section 4 for the ISA.
 */
`default_nettype none

module braavos_bit_engine (
    input  wire        clk,
    input  wire        rst,

    // CSR port (engine-local offsets 0..31)
    input  wire        csr_we,
    input  wire        csr_re,
    input  wire [4:0]  csr_addr,
    input  wire [15:0] csr_wdata,
    output reg  [15:0] csr_rdata,
    input  wire [1:0]  late_addr,        // offsets 26 to 29, a clock after the request
    output wire [15:0] late_rdata,

    // Global start/stop (GCTRL), one bit per engine
    input  wire        g_start,
    input  wire        g_stop,

    // Program fetch from this engine's store
    output wire [5:0]  pc_o,
    output wire        running,
    output wire        long_prog,
    input  wire [15:0] instr,

    // Shared time base (free-running) and signal flags
    input  wire [7:0]  timer_lo,
    input  wire [3:0]  sig,
    output wire [3:0]  sig_set,
    output wire [3:0]  sig_clr,

    // Lanes (lane_in is synchronised, before per-lane inversion)
    input  wire [3:0]  lane_in,
    input  wire [3:0]  lane_in_h,   // the same pins half a clock earlier
    output wire [3:0]  lane_out,
    output wire [3:0]  lane_oe,
    output wire [3:0]  loop_out,    // lane_out and lane_oe without half-clock delays: the chip's own
    output wire [3:0]  loop_oe,     // inputs listen to these, so that they keep a whole clock
    output wire [19:0] lane_in_sel,

    // CRC taps (one data bit per strobe) and init strobes
    output reg         tx_crc_v,
    output reg         tx_crc_bit,
    output reg         rx_crc_v,
    output reg         rx_crc_bit,
    output reg         crc_init_tx,
    output reg         crc_init_rx,

    // Learner: takes received words, queues words to send
    input  wire        lrn_pop,
    output wire [10:0] lrn_word,
    input  wire        lrn_push,
    input  wire        lrn_flush,
    input  wire [10:0] lrn_wdata,

    // Events for the byte-engine
    output wire        irq,
    output wire        rx_avail,
    output wire        tx_space
);

  // ------------------------------------------------------------------
  // Opcodes and sub-codes
  // ------------------------------------------------------------------
  localparam OP_JMP = 3'd0, OP_WAIT = 3'd1, OP_OUT = 3'd2, OP_IN = 3'd3,
             OP_SET = 3'd4, OP_LD = 3'd5, OP_CTL = 3'd6;
  localparam CODE_NRZI = 2'd1, CODE_MAN = 2'd2;   // 0 = raw

  // ------------------------------------------------------------------
  // Configuration registers
  // ------------------------------------------------------------------
  reg        run;
  reg [5:0]  cfg_start;
  reg [5:0]  cfg_wrap_top, cfg_wrap_bot;
  reg [15:0] cfg_div_int;
  reg [7:0]  cfg_div_frac;
  reg        cfg_half;      // DIV_FRAC[8]: outputs follow the tick's fraction to half a clock
  reg [3:0]  cfg_late;      // DIV_FRAC[12:9]: these lanes change half a clock late
  reg        cfg_hin;       // DIV_FRAC[13]: inputs on half clocks: edges are placed and IN samples to half a clock
  reg [11:0] cfg_shift;     // [3:0] tx thr, [7:4] rx thr, [8] tx lsb, [9] rx lsb, [10] autopull, [11] autopush
  reg [13:0] cfg_code;      // see docs
  reg [15:0] cfg_lane;      // per lane: [0] od [1] inv_out [2] inv_in [3] oe
  reg [4:0]  cfg_in0, cfg_in1, cfg_in2, cfg_in3;
  reg [5:0]  cfg_ss;        // [1:0] side-set lane, [2] diff pair, [3] clock recovery in half mode,
                            // [5:4] pace: ticks from the divider, or at rises, falls or both of a lane
  reg [7:0]  rf_mask [0:3];
  reg [7:0]  rf_match[0:3];
  reg [7:0]  rf_ctl  [0:3]; // [4:0] count, [5] value, [6] irq, [7] en

  reg [12:0] cfg_trap;      // [5:0] target, [7:6] lane, [8] on lane rise, [9] on timeout, [11:10] signal, [12] on signal
  reg [15:0] cfg_tlim;      // timeout limit
  reg [4:0]  cfg_2;         // [1:0] time unit: clock, 16, 256 clocks, tick; [2] mark on pin WAIT; [3] free flow
                            // [4] long program: words 32 to 63 are in the neighbour's store

  wire [4:0] tx_thr   = (cfg_shift[3:0] == 4'd0) ? 5'd16 : {1'b0, cfg_shift[3:0]};
  wire [4:0] rx_thr   = (cfg_shift[7:4] == 4'd0) ? 5'd16 : {1'b0, cfg_shift[7:4]};
  wire       tx_lsb   = cfg_shift[8];
  wire       rx_lsb   = cfg_shift[9];
  wire       autopull = cfg_shift[10];
  wire       autopush = cfg_shift[11];
  wire [1:0] tx_code  = cfg_code[1:0];
  wire [1:0] rx_code  = cfg_code[3:2];
  wire [3:0] stuff_n  = {1'b0, cfg_code[6:4]} + 4'd1;
  wire       ones_only= cfg_code[7];
  wire       tx_stuff = cfg_code[8];
  wire       rx_dstuf = cfg_code[9];
  wire       man_pol  = cfg_code[10];
  wire       dpll_en  = cfg_code[11];
  wire [1:0] dpll_lane= cfg_code[13:12];
  wire       dpll_half= cfg_ss[3];

  assign lane_in_sel = {cfg_in3, cfg_in2, cfg_in1, cfg_in0};

  // ------------------------------------------------------------------
  // Datapath state
  // ------------------------------------------------------------------
  reg [5:0]  pc;
  reg [4:0]  dly_cnt;
  reg        phase;          // Manchester half-bit phase
  reg        m_bit, m_stuff; // Manchester TX: bit and stuff decision held across phases
  reg        man_s0;         // Manchester RX: first-half sample
  reg [7:0]  x_reg, y_reg;
  reg [15:0] tsr, rsr;
  reg [4:0]  tx_cnt, rx_cnt;
  reg [3:0]  lane_val;
  reg [3:0]  tx_run, rx_run;
  reg        tx_last, rx_last, rx_prev;
  // A stuffed bit repeats only its OUT or IN, but must last as long as a pass through the whole loop.
  // So the ticks between one coded bit and the next are counted, and a stuffed bit waits that long.
  reg [4:0]  tx_gap, rx_gap;       // ticks since the last coded bit, 31 at most
  reg [4:0]  tx_wait, rx_wait;     // the last gap between two bits
  reg        tx_seen, rx_seen;     // counting since a coded bit, and nothing has stalled
  reg        tx_timed, rx_timed;   // tx_wait, rx_wait hold a gap
  reg        rflx_hit, rflx_val, coll, err, irq_f, doorbell;
  reg [15:0] div_cnt;
  reg [7:0]  frac_acc;
  reg [3:0]  lane_d;
  reg [15:0] elapsed;        // time units since the last mark, saturating
  reg        armed, trap_q, late_q;
  reg        pace_go;        // pace: WAIT with resync gives one tick without an edge

  assign pc_o = pc;
  assign running = run;
  assign long_prog = cfg_2[4];

  // ------------------------------------------------------------------
  // Lanes
  // ------------------------------------------------------------------
  wire [3:0] l_od, l_invo, l_invi, l_oe;
  reg  [3:0] lane_n;
  wire [3:0] lane_pin;      // lane_val as the pin shows it, up to half a clock later
  wire [3:0] lane_d_n = (csr_we && csr_addr == 5'd15) ? csr_wdata[3:0] : lane_n;
  genvar gi;
  generate
    for (gi = 0; gi < 4; gi = gi + 1) begin : g_lane
      assign l_od[gi]     = cfg_lane[4*gi + 0];
      assign l_invo[gi]   = cfg_lane[4*gi + 1];
      assign l_invi[gi]   = cfg_lane[4*gi + 2];
      assign l_oe[gi]     = cfg_lane[4*gi + 3];
      assign lane_oe[gi]  = l_od[gi] ? ~lane_pin[gi] : l_oe[gi];
      assign lane_out[gi] = l_od[gi] ? 1'b0 : (lane_pin[gi] ^ l_invo[gi]);
      assign loop_oe[gi]  = l_od[gi] ? ~lane_val[gi] : l_oe[gi];
      assign loop_out[gi] = l_od[gi] ? 1'b0 : (lane_val[gi] ^ l_invo[gi]);
      braavos_halfedge u_half (.clk(clk), .rst(rst), .next(lane_d_n[gi]), .level(lane_val[gi]),
                               .late(cfg_late[gi] | (cfg_half & frac_acc[7])), .pin(lane_pin[gi]));
    end
  endgenerate
  wire [3:0] lin   = lane_in ^ l_invi;
  wire [3:0] lin_h = lane_in_h ^ l_invi;
  // What IN reads. On half clocks the sample is a clock old, so that the half clock before and after the
  // tick are both known: the fraction of the tick picks one.
  wire [3:0] lin_s = !cfg_hin ? lin : frac_acc[7] ? lin_h : lane_d;

  // ------------------------------------------------------------------
  // FIFOs (mid-plane)
  // ------------------------------------------------------------------
  wire        txf_csr  = csr_we && (csr_addr == 5'd12);
  wire        txf_push = txf_csr | lrn_push;
  wire        rxf_pop  = (csr_re && (csr_addr == 5'd13)) | lrn_pop;
  assign      lrn_word = rxf_head[10:0];
  reg         txf_pop, rxf_push;
  reg  [15:0] rxf_wdata;
  wire [15:0] txf_head, rxf_head;
  wire        txf_empty, txf_full, rxf_empty, rxf_full;
  wire [2:0]  txf_level, rxf_level;

  braavos_fifo u_txf (.clk(clk), .rst(rst | lrn_flush), .push(txf_push), .wdata(txf_csr ? csr_wdata : {5'd0, lrn_wdata}), .pop(txf_pop),
                      .rdata(txf_head), .empty(txf_empty), .full(txf_full), .level(txf_level));
  braavos_fifo u_rxf (.clk(clk), .rst(rst), .push(rxf_push), .wdata(rxf_wdata), .pop(rxf_pop),
                      .rdata(rxf_head), .empty(rxf_empty), .full(rxf_full), .level(rxf_level));

  assign rx_avail = ~rxf_empty;
  assign tx_space = ~txf_full;
  assign irq      = irq_f;

  // ------------------------------------------------------------------
  // Helpers
  // ------------------------------------------------------------------
  // Left-align (MSB first) or keep (LSB first) a FIFO word in the TSR.
  function [15:0] tx_align;
    input [15:0] d;
    input [4:0]  thr;
    input        lsb;
    begin
      tx_align = lsb ? d : (d << (5'd16 - thr));
    end
  endfunction

  // Received bits right-aligned, oldest bit first (MSB first) or as sent (LSB first).
  function [15:0] rx_align;
    input [15:0] r;
    input [4:0]  cnt;
    input        lsb;
    reg   [4:0]  c;
    begin
      c = (cnt > 5'd16) ? 5'd16 : cnt;
      if (lsb) rx_align = (c == 5'd0) ? 16'd0 : (r >> (5'd16 - c));
      else     rx_align = r & ~(16'hFFFF << c);
    end
  endfunction

  // ------------------------------------------------------------------
  // Divider
  // ------------------------------------------------------------------
  wire [15:0] div_i = (cfg_div_int == 16'd0) ? 16'd1 : cfg_div_int;
  // Pace: the ticks are the edges of a lane (CODE bits 13:12), so a program runs in step with a clock
  // from outside, whatever its rate, and stands still while that clock does.
  wire        pace_on   = (cfg_ss[5:4] != 2'd0);
  wire        pace_edge = (cfg_ss[4] &  lin[dpll_lane] & ~lane_d[dpll_lane])
                        | (cfg_ss[5] & ~lin[dpll_lane] &  lane_d[dpll_lane]);
  wire        tick  = run && (pace_on ? (pace_go | pace_edge) : (div_cnt <= 16'd1));
  wire [8:0]  frac_sum = {1'b0, frac_acc} + {1'b0, cfg_div_frac};
  // Clock recovery restarts the tick at every edge, with a whole tick or, in half mode, with half a
  // tick. Half mode is for programs with one tick per sample: they then sample halfway between edges.
  // An edge on the clock of a tick is late: that tick is the sample, and the next one follows from it.
  wire [15:0] half_i    = dpll_half ? {1'b0, div_i[15:1]} : div_i;
  wire [15:0] late_i    = dpll_half ? div_i + half_i : div_i;
  wire        dpll_edge = dpll_en && (lin[dpll_lane] != lane_d[dpll_lane]);
  // On half clocks an edge is known to have come in the first or the second half of its clock, and the
  // restart keeps the fraction: {clocks, 1/256} until the next tick, for either half and for a tick that
  // has already sampled the new level on this very clock.
  wire [23:0] tick_f    = {div_i, cfg_div_frac};
  wire [23:0] base_f    = dpll_half ? {1'b0, tick_f[23:1]} : tick_f;
  wire [23:0] edge1_f   = base_f + 24'h000080;
  wire [23:0] edge2_f   = base_f + 24'h000100;
  wire [23:0] edge3_f   = edge1_f + tick_f;

  // ------------------------------------------------------------------
  // Instruction decode
  // ------------------------------------------------------------------
  wire [2:0] op     = instr[15:13];
  wire [1:0] ss     = instr[12:11];
  wire [2:0] dly    = instr[10:8];
  wire [7:0] arg    = instr[7:0];
  wire [1:0] a_lane = arg[7:6];
  wire [5:0] next_pc_seq = (pc == cfg_wrap_top) ? cfg_wrap_bot : (pc + 6'd1);

  // Interval counter
  // One comparator: against the next TX word in `wait time`, against the timeout limit otherwise
  wire        el_play = (op == OP_WAIT) && (w_src == 4'd5);
  wire        el_ge   = (elapsed >= (el_play ? txf_head : cfg_tlim));
  wire        el_due  = el_ge && !txf_empty;
  wire        el_late = el_ge && !el_play;

  // WAIT fields
  wire       w_pol    = arg[7];
  wire       w_resync = arg[6];
  wire [1:0] w_lane   = arg[5:4];
  wire [3:0] w_src    = arg[3:0];

  wire       tx_avail = (~txf_empty) | (tx_cnt != 5'd0);

  reg cond_raw;
  always @* begin
    case (instr[11:8])
      4'd0:    cond_raw = 1'b1;
      4'd1:    cond_raw = (x_reg != 8'd0);
      4'd2:    cond_raw = (y_reg != 8'd0);
      4'd3:    cond_raw = lin[a_lane];
      4'd4:    cond_raw = rflx_hit;
      4'd5:    cond_raw = coll;
      4'd6:    cond_raw = tx_avail;
      4'd7:    cond_raw = ~rxf_full;
      4'd8:    cond_raw = err;
      4'd9:    cond_raw = (tx_cnt == 5'd0);
      4'd10:   cond_raw = doorbell;
      4'd11:   cond_raw = el_late;
      4'd12:   cond_raw = sig[instr[7:6]];
      default: cond_raw = 1'b0;
    endcase
  end
  wire jmp_taken = cond_raw ^ instr[12];

  reg wait_true;
  always @* begin
    case (w_src)
      4'd0:    wait_true = (lin[w_lane] == w_pol);
      4'd1:    wait_true = w_pol ? (lin[w_lane] & ~lane_d[w_lane]) : (~lin[w_lane] & lane_d[w_lane]);
      4'd2:    wait_true = (tx_avail == w_pol);
      4'd3:    wait_true = (doorbell == w_pol);
      4'd4:    wait_true = (rflx_hit == w_pol);
      4'd5:    wait_true = el_due;
      4'd6:    wait_true = sig[w_lane];
      4'd7:    wait_true = elapsed[arg[7:4]];   // 2^n time units
      4'd8:    wait_true = el_late;
      default: wait_true = 1'b0;
    endcase
  end

  // ------------------------------------------------------------------
  // Received word and reflex match, worked out for a 0 and for a 1 so that the
  // sampled lane, the latest signal here, only picks between the two
  // ------------------------------------------------------------------
  wire [4:0]  in_cnt  = (rx_cnt == 5'd31) ? 5'd31 : rx_cnt + 5'd1;
  wire [15:0] in_al0  = rx_align(rx_lsb ? {1'b0, rsr[15:1]} : {rsr[14:0], 1'b0}, in_cnt, rx_lsb);
  wire [15:0] in_al1  = rx_align(rx_lsb ? {1'b1, rsr[15:1]} : {rsr[14:0], 1'b1}, in_cnt, rx_lsb);
  reg  [1:0]  in_hit, in_val, in_irq;   // indexed by the received bit
  integer     m;
  always @* begin
    in_hit = 2'b00; in_val = 2'b00; in_irq = 2'b00;
    // lowest firing slot wins
    for (m = 3; m >= 0; m = m - 1) begin
      if (rf_ctl[m][7] && rf_ctl[m][4:0] == in_cnt) begin
        if ((in_al0[7:0] & rf_mask[m]) == rf_match[m]) begin
          in_hit[0] = 1'b1; in_val[0] = rf_ctl[m][5]; in_irq[0] = rf_ctl[m][6];
        end
        if ((in_al1[7:0] & rf_mask[m]) == rf_match[m]) begin
          in_hit[1] = 1'b1; in_val[1] = rf_ctl[m][5]; in_irq[1] = rf_ctl[m][6];
        end
      end
    end
  end

  // ------------------------------------------------------------------
  // Next-state logic
  // ------------------------------------------------------------------
  reg [5:0]  pc_n;
  reg [4:0]  dly_n;
  reg        phase_n, m_bit_n, m_stuff_n, man_s0_n;
  reg [7:0]  x_n, y_n;
  reg [15:0] tsr_n, rsr_n;
  reg [4:0]  tx_cnt_n, rx_cnt_n;
  reg [3:0]  tx_run_n, rx_run_n;
  reg        tx_last_n, rx_last_n, rx_prev_n;
  reg [4:0]  tx_gap_n, rx_gap_n, tx_wait_n, rx_wait_n;
  reg        tx_seen_n, rx_seen_n, tx_timed_n, rx_timed_n;
  reg        rflx_hit_n, rflx_val_n, coll_n, err_n, irq_n, run_n;
  reg        resync;
  reg        stuff_en_tx_n, stuff_en_rx_n;
  reg        mark, armed_n, dpll_n;
  reg [3:0]  oe_n, sset, sclr;

  // scratch
  reg        need_load, data_bit, line_bit, is_stuff, b, accept;
  reg [15:0] eff_tsr, new_rsr, aligned;
  reg [4:0]  eff_cnt, new_cnt;
  reg [7:0]  ld_val;
  integer    k;
  integer    ri;

  wire flags_w = csr_we && (csr_addr == 5'd14);
  // Instructions that do not touch the wire need no tick: WAIT always, the others in free flow.
  // NOP, DRIVE and RELEASE keep their tick.
  wire untimed = (op == OP_WAIT) ||
                 (cfg_2[3] && (op == OP_JMP || op == OP_LD ||
                               (op == OP_CTL && (arg[7:4] < 4'd7 || arg[7:4] > 4'd9))));
  // the edge that restarts the tick came in the first half of its clock
  wire hin_first = resync ? (lin_h[w_lane] == lin[w_lane]) : (lin_h[dpll_lane] == lin[dpll_lane]);
  wire issue = run && (dly_cnt == 5'd0) && (tick || untimed);

  always @* begin
    pc_n = pc; dly_n = dly_cnt; phase_n = phase; m_bit_n = m_bit; m_stuff_n = m_stuff;
    man_s0_n = man_s0; x_n = x_reg; y_n = y_reg; tsr_n = tsr; rsr_n = rsr;
    tx_cnt_n = tx_cnt; rx_cnt_n = rx_cnt; lane_n = lane_val;
    tx_run_n = tx_run; rx_run_n = rx_run; tx_last_n = tx_last; rx_last_n = rx_last;
    rx_prev_n = rx_prev; rflx_val_n = rflx_val;
    // A write to FLAGS clears first, so an event on the same clock is not lost
    rflx_hit_n = rflx_hit & ~(flags_w & csr_wdata[0]);
    coll_n     = coll     & ~(flags_w & csr_wdata[1]);
    err_n      = err      & ~(flags_w & csr_wdata[2]);
    irq_n      = irq_f    & ~(flags_w & csr_wdata[3]);
    run_n = run; resync = 1'b0;
    stuff_en_tx_n = tx_stuff; stuff_en_rx_n = rx_dstuf;
    txf_pop = 1'b0; rxf_push = 1'b0; rxf_wdata = 16'd0;
    tx_crc_v = 1'b0; tx_crc_bit = 1'b0; rx_crc_v = 1'b0; rx_crc_bit = 1'b0;
    crc_init_tx = 1'b0; crc_init_rx = 1'b0;
    need_load = 1'b0; data_bit = 1'b0; line_bit = 1'b0; is_stuff = 1'b0; b = 1'b0; accept = 1'b0;
    eff_tsr = tsr; eff_cnt = tx_cnt; new_rsr = rsr; new_cnt = rx_cnt; aligned = 16'd0;
    ld_val = 8'd0;
    mark = 1'b0; dpll_n = dpll_en; armed_n = armed; oe_n = l_oe; sset = 4'd0; sclr = 4'd0;

    tx_gap_n = tx_gap; tx_wait_n = tx_wait; tx_seen_n = tx_seen; tx_timed_n = tx_timed;
    rx_gap_n = rx_gap; rx_wait_n = rx_wait; rx_seen_n = rx_seen; rx_timed_n = rx_timed;
    if (tick) begin
      if (dly_cnt != 5'd0) dly_n = dly_cnt - 5'd1;
      if (tx_gap != 5'd31) tx_gap_n = tx_gap + 5'd1;
      if (rx_gap != 5'd31) rx_gap_n = rx_gap + 5'd1;
    end

    if (issue) begin
      // Side-set (on the first phase of an instruction; WAIT only when it completes)
      if (ss != 2'b00 && op != OP_JMP && op != OP_LD && phase == 1'b0 &&
          (op != OP_WAIT || wait_true)) begin
        case (ss)
          2'b01: lane_n[cfg_ss[1:0]] = 1'b0;
          2'b10: lane_n[cfg_ss[1:0]] = 1'b1;
          default: lane_n[cfg_ss[1:0]] = ~lane_val[cfg_ss[1:0]];
        endcase
      end

      case (op)
        // ---------------------------------------------------------- JMP
        OP_JMP: begin
          if (instr[11:8] == 4'd1 && x_reg != 8'd0) x_n = x_reg - 8'd1;
          if (instr[11:8] == 4'd2 && y_reg != 8'd0) y_n = y_reg - 8'd1;
          pc_n = jmp_taken ? instr[5:0] : next_pc_seq;
        end

        // ---------------------------------------------------------- WAIT
        OP_WAIT: begin
          if (wait_true) begin
            resync = w_resync && (w_src != 4'd7);
            if (w_src == 4'd0 || w_src == 4'd1) rx_prev_n = lin[w_lane];
            tx_seen_n = 1'b0; rx_seen_n = 1'b0;
            dly_n = {2'd0, dly};
            pc_n  = next_pc_seq;
            if (w_src == 4'd5) txf_pop = 1'b1;
            if (w_src == 4'd5 || (w_src <= 4'd1 && cfg_2[2])) mark = 1'b1;
            if (w_src == 4'd6) sclr[w_lane] = 1'b1;
          end
        end

        // ---------------------------------------------------------- OUT
        OP_OUT: begin
          case (arg[5:4])
            2'd0: begin
              need_load = (tx_cnt == 5'd0) && autopull && (phase == 1'b0);
              if (need_load && txf_empty) begin
                // stall: retry on the next tick
                tx_seen_n = 1'b0; rx_seen_n = 1'b0;
              end else begin
                if (need_load) begin
                  txf_pop = 1'b1;
                  eff_tsr = tx_align(txf_head, tx_thr, tx_lsb);
                  eff_cnt = tx_thr;
                end
                data_bit = tx_lsb ? eff_tsr[0] : eff_tsr[15];
                if (phase == 1'b0) begin
                  if (tx_seen) begin tx_wait_n = tx_gap; tx_timed_n = 1'b1; end
                  is_stuff = tx_stuff && (tx_run == stuff_n);
                  line_bit = is_stuff ? (ones_only ? 1'b0 : ~tx_last) : data_bit;
                  // run-length tracker
                  if (ones_only) tx_run_n = line_bit ? tx_run + 4'd1 : 4'd0;
                  else           tx_run_n = (line_bit == tx_last) ? tx_run + 4'd1 : 4'd1;
                  tx_last_n = line_bit;
                end else begin
                  is_stuff = m_stuff;
                  line_bit = m_bit;
                end
                tsr_n = eff_tsr; tx_cnt_n = eff_cnt;
                if (tx_code == CODE_MAN && phase == 1'b0) begin
                  // first half: complement of the bit (IEEE 802.3) or the bit (pol=1)
                  lane_n[a_lane] = man_pol ? line_bit : ~line_bit;
                  m_bit_n = line_bit; m_stuff_n = is_stuff;
                  phase_n = 1'b1;
                  dly_n   = {2'd0, dly};          // replay for the second half
                end else begin
                  if (tx_code == CODE_MAN)       lane_n[a_lane] = man_pol ? ~line_bit : line_bit;
                  else if (tx_code == CODE_NRZI) lane_n[a_lane] = line_bit ? lane_val[a_lane] : ~lane_val[a_lane];
                  else                           lane_n[a_lane] = line_bit;
                  phase_n = 1'b0;
                  dly_n   = {2'd0, dly};
                  tx_seen_n = 1'b1; tx_gap_n = 5'd0;
                  if (is_stuff) begin
                    if (tx_timed_n) dly_n = tx_wait_n;
                  end else begin
                    tsr_n    = tx_lsb ? {1'b0, eff_tsr[15:1]} : {eff_tsr[14:0], 1'b0};
                    tx_cnt_n = (eff_cnt == 5'd0) ? 5'd0 : eff_cnt - 5'd1;
                    tx_crc_v = arg[3]; tx_crc_bit = line_bit;
                    pc_n     = next_pc_seq;
                  end
                end
                if (cfg_ss[2]) lane_n[a_lane ^ 2'd1] = ~lane_n[a_lane];
              end
            end
            2'd1: begin lane_n[a_lane] = 1'b0; dly_n = {2'd0, dly}; pc_n = next_pc_seq; end
            2'd2: begin lane_n[a_lane] = 1'b1; dly_n = {2'd0, dly}; pc_n = next_pc_seq; end
            default: begin
              lane_n[a_lane] = rflx_hit ? rflx_val : 1'b1;
              dly_n = {2'd0, dly}; pc_n = next_pc_seq;
            end
          endcase
        end

        // ---------------------------------------------------------- IN
        OP_IN: begin
          dly_n = {2'd0, dly};
          // collision: lane driven/released high but the wire reads low
          if ((l_od[a_lane] | l_oe[a_lane]) && lane_val[a_lane] && !lin_s[a_lane])
            coll_n = 1'b1;
          if (!arg[5]) begin
            b = lin_s[a_lane]; accept = 1'b1;
          end else if (rx_code == CODE_MAN && phase == 1'b0) begin
            if (rx_seen) begin rx_wait_n = rx_gap; rx_timed_n = 1'b1; end
            man_s0_n = lin_s[a_lane];
            phase_n  = 1'b1;          // replay for the second half
          end else begin
            if (rx_code == CODE_MAN) begin
              b = man_pol ? ~lin_s[a_lane] : lin_s[a_lane];
              if (man_s0 == lin_s[a_lane]) err_n = 1'b1;
              phase_n = 1'b0;
            end else if (rx_code == CODE_NRZI) begin
              b = (lin_s[a_lane] == rx_prev);
              rx_prev_n = lin_s[a_lane];
            end else begin
              b = lin_s[a_lane];
            end
            if (rx_seen && rx_code != CODE_MAN) begin rx_wait_n = rx_gap; rx_timed_n = 1'b1; end
            rx_seen_n = 1'b1; rx_gap_n = 5'd0;
            is_stuff = rx_dstuf && (rx_run == stuff_n);
            if (is_stuff && (ones_only ? b : (b == rx_last))) err_n = 1'b1;
            if (ones_only) rx_run_n = b ? rx_run + 4'd1 : 4'd0;
            else           rx_run_n = (b == rx_last) ? rx_run + 4'd1 : 4'd1;
            rx_last_n = b;
            accept = !is_stuff;
          end

          if (accept) begin
            new_rsr = rx_lsb ? {b, rsr[15:1]} : {rsr[14:0], b};
            new_cnt = in_cnt;
            aligned = b ? in_al1 : in_al0;
            rsr_n = new_rsr; rx_cnt_n = new_cnt;
            rx_crc_v = arg[4]; rx_crc_bit = b;
            // reflex table
            if (in_hit[b]) begin
              rflx_hit_n = 1'b1;
              rflx_val_n = in_val[b];
              if (in_irq[b]) irq_n = 1'b1;
            end
            if (autopush && new_cnt == rx_thr) begin
              if (rxf_full) err_n = 1'b1;
              else begin rxf_push = 1'b1; rxf_wdata = aligned; end
              rx_cnt_n = 5'd0;
            end
            pc_n = next_pc_seq;
          end else if (is_stuff && rx_timed_n) begin
            dly_n = rx_wait_n;
          end
          // otherwise: Manchester first half or a stuff bit; the instruction replays
        end

        // ---------------------------------------------------------- SET
        OP_SET: begin
          for (k = 0; k < 4; k = k + 1)
            if (arg[4 + k]) lane_n[k] = arg[k];
          dly_n = {2'd0, dly}; pc_n = next_pc_seq;
        end

        // ---------------------------------------------------------- LD
        OP_LD: begin
          aligned = rx_align(rsr, rx_cnt, rx_lsb);
          ld_val  = (instr[11:10] == 2'd0) ? arg : (instr[11:10] == 2'd1) ? aligned[7:0] : {3'd0, rx_cnt};
          if (instr[12] == 1'b0) x_n = ld_val;
          else                   y_n = ld_val;
          dly_n = 5'd0; pc_n = next_pc_seq;
        end

        // ---------------------------------------------------------- CTL
        OP_CTL: begin
          dly_n = {2'd0, dly}; pc_n = next_pc_seq;
          case (arg[7:4])
            4'd0: begin // PULL
              if (!txf_empty) begin
                txf_pop = 1'b1;
                tsr_n = tx_align(txf_head, tx_thr, tx_lsb);
                tx_cnt_n = tx_thr;
              end else if (arg[0]) begin
                pc_n = pc; dly_n = 5'd0;     // block
                tx_seen_n = 1'b0; rx_seen_n = 1'b0;
              end
            end
            4'd1: begin // PUSH
              if (!rxf_full) begin
                rxf_push = 1'b1; rxf_wdata = rx_align(rsr, rx_cnt, rx_lsb); rx_cnt_n = 5'd0;
              end else if (arg[0]) begin
                pc_n = pc; dly_n = 5'd0;
                tx_seen_n = 1'b0; rx_seen_n = 1'b0;
              end else begin
                err_n = 1'b1;
              end
            end
            4'd2: irq_n = 1'b1;
            4'd3: begin // CLR
              if (arg[0]) rflx_hit_n = 1'b0;
              if (arg[1]) coll_n = 1'b0;
              if (arg[2]) err_n = 1'b0;
              if (arg[3]) begin rx_cnt_n = 5'd0; rsr_n = 16'd0; rx_run_n = 4'd0; end
            end
            4'd4: begin crc_init_tx = arg[0]; crc_init_rx = arg[1]; end
            4'd5: begin // MODE
              stuff_en_tx_n = arg[0]; stuff_en_rx_n = arg[1];
              tx_run_n = 4'd0; rx_run_n = 4'd0;
              if (arg[3]) dpll_n = arg[2];    // clock recovery must be off while sending
            end
            4'd6: run_n = 1'b0; // HALT
            4'd8: oe_n = l_oe | arg[3:0];    // DRIVE
            4'd9: oe_n = l_oe & ~arg[3:0];   // RELEASE
            4'd10: sset = arg[3:0];
            4'd11: begin                    // MARK (a0), STAMP (a1)
              mark = 1'b1;
              if (arg[1]) begin
                if (rxf_full) err_n = 1'b1;
                else begin rxf_push = 1'b1; rxf_wdata = elapsed; end
              end
            end
            4'd12: armed_n = arg[0];
            default: ;
          endcase
        end

        default: begin dly_n = {2'd0, dly}; pc_n = next_pc_seq; end
      endcase
    end

    // Trap: the instruction in this clock still takes effect, only the program counter is redirected
    if (run && armed && trap_q) begin
      pc_n = cfg_trap[5:0]; dly_n = 5'd0; phase_n = 1'b0; armed_n = 1'b0;
      tx_seen_n = 1'b0; rx_seen_n = 1'b0;
      if (cfg_trap[12]) sclr[cfg_trap[11:10]] = 1'b1;
    end
  end
  assign sig_set = sset;
  assign sig_clr = sclr;

  // ------------------------------------------------------------------
  // Time and traps
  // ------------------------------------------------------------------
  wire el_en = (cfg_2[1:0] == 2'd0) ? 1'b1 : (cfg_2[1:0] == 2'd1) ? (timer_lo[3:0] == 4'hF) :
               (cfg_2[1:0] == 2'd2) ? (timer_lo == 8'hFF) : tick;
  wire trap_ev = (cfg_trap[8]  && lin[cfg_trap[7:6]] && !lane_d[cfg_trap[7:6]]) ||
                 (cfg_trap[9]  && el_late && !late_q) ||
                 (cfg_trap[12] && sig[cfg_trap[11:10]]);

  // ------------------------------------------------------------------
  // Registers
  // ------------------------------------------------------------------
  wire csr_ctrl_w = csr_we && (csr_addr == 5'd0);
  wire do_start   = g_start || (csr_ctrl_w && (csr_wdata[1] || (csr_wdata[0] && !run)));
  wire do_stop    = g_stop  || (csr_ctrl_w && !csr_wdata[0]);

  always @(posedge clk) begin
    if (rst) begin
      run <= 1'b0;
      cfg_start <= 6'd0; cfg_wrap_top <= 6'd63; cfg_wrap_bot <= 6'd0;
      cfg_div_int <= 16'd1; cfg_div_frac <= 8'd0; cfg_half <= 1'b0; cfg_late <= 4'd0; cfg_hin <= 1'b0;
      cfg_shift <= 12'd0; cfg_code <= 14'd0; cfg_lane <= 16'd0;
      cfg_in0 <= 5'd0; cfg_in1 <= 5'd0; cfg_in2 <= 5'd0; cfg_in3 <= 5'd0;
      cfg_ss <= 6'd0;
      for (ri = 0; ri < 4; ri = ri + 1) begin
        rf_mask[ri] <= 8'd0; rf_match[ri] <= 8'd0; rf_ctl[ri] <= 8'd0;
      end
      pc <= 6'd0; dly_cnt <= 5'd0; phase <= 1'b0; m_bit <= 1'b0; m_stuff <= 1'b0; man_s0 <= 1'b0;
      x_reg <= 8'd0; y_reg <= 8'd0; tsr <= 16'd0; rsr <= 16'd0; tx_cnt <= 5'd0; rx_cnt <= 5'd0;
      tx_gap <= 5'd0; rx_gap <= 5'd0; tx_wait <= 5'd0; rx_wait <= 5'd0;
      tx_seen <= 1'b0; rx_seen <= 1'b0; tx_timed <= 1'b0; rx_timed <= 1'b0;
      lane_val <= 4'hF; tx_run <= 4'd0; rx_run <= 4'd0; tx_last <= 1'b0; rx_last <= 1'b0; rx_prev <= 1'b1;
      rflx_hit <= 1'b0; rflx_val <= 1'b1; coll <= 1'b0; err <= 1'b0; irq_f <= 1'b0; doorbell <= 1'b0;
      div_cnt <= 16'd1; frac_acc <= 8'd0; lane_d <= 4'd0; pace_go <= 1'b0;
      cfg_trap <= 13'd0; cfg_tlim <= 16'd0; cfg_2 <= 5'd0;
      elapsed <= 16'd0; armed <= 1'b0; trap_q <= 1'b0; late_q <= 1'b0;
    end else begin
      lane_d <= lin;
      cfg_lane[3] <= oe_n[0]; cfg_lane[7] <= oe_n[1]; cfg_lane[11] <= oe_n[2]; cfg_lane[15] <= oe_n[3];

      // ---------------- interval counter and trap
      if (mark || !run)              elapsed <= {15'd0, cfg_2[1:0] == 2'd0};   // reads n after n clocks
      else if (el_en && !(&elapsed)) elapsed <= elapsed + 16'd1;
      late_q <= el_late;
      armed  <= armed_n;
      trap_q <= run && armed && trap_ev;

      // ---------------- execution state
      pc <= pc_n; dly_cnt <= dly_n; phase <= phase_n; m_bit <= m_bit_n; m_stuff <= m_stuff_n;
      man_s0 <= man_s0_n; x_reg <= x_n; y_reg <= y_n; tsr <= tsr_n; rsr <= rsr_n;
      tx_cnt <= tx_cnt_n; rx_cnt <= rx_cnt_n; lane_val <= lane_d_n;
      tx_run <= tx_run_n; rx_run <= rx_run_n; tx_last <= tx_last_n; rx_last <= rx_last_n;
      tx_gap <= tx_gap_n; rx_gap <= rx_gap_n; tx_wait <= tx_wait_n; rx_wait <= rx_wait_n;
      tx_seen <= tx_seen_n; rx_seen <= rx_seen_n; tx_timed <= tx_timed_n; rx_timed <= rx_timed_n;
      rx_prev <= rx_prev_n; rflx_hit <= rflx_hit_n; rflx_val <= rflx_val_n; coll <= coll_n;
      err <= err_n; irq_f <= irq_n; run <= run_n;
      cfg_code[8] <= stuff_en_tx_n; cfg_code[9] <= stuff_en_rx_n; cfg_code[11] <= dpll_n;

      pace_go <= run & (resync | (pace_go & ~tick));

      // ---------------- divider
      if (!run) begin
        div_cnt <= 16'd1; frac_acc <= 8'd0;
      end else if (cfg_hin && (resync || dpll_edge)) begin
        {div_cnt, frac_acc} <= !hin_first ? edge2_f : (tick && !resync && frac_acc[7]) ? edge3_f : edge1_f;
      end else if (resync || dpll_edge) begin
        div_cnt <= (tick && !resync) ? late_i : half_i; frac_acc <= 8'd0;
      end else if (tick) begin
        div_cnt <= div_i + {15'd0, frac_sum[8]};
        frac_acc <= frac_sum[7:0];
      end else begin
        div_cnt <= div_cnt - 16'd1;
      end

      // ---------------- start / stop (override execution)
      if (do_start) begin
        run <= 1'b1; pc <= cfg_start; dly_cnt <= 5'd0; phase <= 1'b0;
        div_cnt <= 16'd1; frac_acc <= 8'd0; pace_go <= 1'b0;
        tx_cnt <= 5'd0; rx_cnt <= 5'd0; tx_run <= 4'd0; rx_run <= 4'd0;
        tx_seen <= 1'b0; rx_seen <= 1'b0; tx_timed <= 1'b0; rx_timed <= 1'b0;
        armed <= 1'b1; trap_q <= 1'b0;
        elapsed <= 16'd1;
      end else if (do_stop) begin
        run <= 1'b0;
      end

      // ---------------- CSR writes
      if (csr_we) begin
        case (csr_addr)
          5'd1:  cfg_start <= csr_wdata[5:0];
          5'd2:  begin cfg_wrap_top <= csr_wdata[5:0]; cfg_wrap_bot <= csr_wdata[13:8]; end
          5'd3:  cfg_div_int <= csr_wdata;
          5'd4:  begin cfg_div_frac <= csr_wdata[7:0]; cfg_half <= csr_wdata[8]; cfg_late <= csr_wdata[12:9]; cfg_hin <= csr_wdata[13]; end
          5'd5:  cfg_shift <= csr_wdata[11:0];
          5'd6:  cfg_code <= csr_wdata[13:0];
          5'd7:  cfg_lane <= csr_wdata;
          5'd8:  begin cfg_in0 <= csr_wdata[4:0]; cfg_in1 <= csr_wdata[12:8]; end
          5'd9:  begin cfg_in2 <= csr_wdata[4:0]; cfg_in3 <= csr_wdata[12:8]; end
          5'd10: cfg_ss <= csr_wdata[5:0];
          5'd26: cfg_trap <= csr_wdata[12:0];
          5'd27: cfg_tlim <= csr_wdata;
          5'd28: cfg_2 <= csr_wdata[4:0];
          default: begin
            if (csr_addr[4] && !csr_addr[3]) begin
              if (!csr_addr[0]) begin
                rf_mask[csr_addr[2:1]]  <= csr_wdata[15:8];
                rf_match[csr_addr[2:1]] <= csr_wdata[7:0];
              end else begin
                rf_ctl[csr_addr[2:1]] <= csr_wdata[7:0];
              end
            end
          end
        endcase
      end
      if (flags_w) begin
        if (csr_wdata[8]) doorbell <= 1'b1;
        if (csr_wdata[9]) doorbell <= 1'b0;
      end
    end
  end

  // ------------------------------------------------------------------
  // CSR reads
  // ------------------------------------------------------------------
  always @* begin
    case (csr_addr)
      5'd0:  csr_rdata = {15'd0, run};
      5'd1:  csr_rdata = {10'd0, cfg_start};
      5'd2:  csr_rdata = {2'd0, cfg_wrap_bot, 2'd0, cfg_wrap_top};
      5'd3:  csr_rdata = cfg_div_int;
      5'd4:  csr_rdata = {2'd0, cfg_hin, cfg_late, cfg_half, cfg_div_frac};
      5'd5:  csr_rdata = {4'd0, cfg_shift};
      5'd6:  csr_rdata = {2'd0, cfg_code};
      5'd7:  csr_rdata = cfg_lane;
      5'd8:  csr_rdata = {3'd0, cfg_in1, 3'd0, cfg_in0};
      5'd9:  csr_rdata = {3'd0, cfg_in3, 3'd0, cfg_in2};
      5'd10: csr_rdata = {10'd0, cfg_ss};
      5'd11: csr_rdata = {2'd0, rxf_level, txf_level, doorbell, txf_full, ~rxf_empty, run, irq_f, err, coll, rflx_hit};
      5'd12: csr_rdata = {13'd0, txf_level};
      5'd13: csr_rdata = rxf_head;
      5'd14: csr_rdata = {6'd0, doorbell, 5'd0, irq_f, err, coll, rflx_hit};
      5'd15: csr_rdata = {x_reg, 2'd0, pc};
      5'd24: csr_rdata = {y_reg, 3'd0, rx_cnt};
      5'd25: csr_rdata = {12'd0, lane_val};
      default: begin
        if (csr_addr[4] && csr_addr[3] == 1'b0)
          csr_rdata = csr_addr[0] ? {8'd0, rf_ctl[csr_addr[2:1]]} : {rf_mask[csr_addr[2:1]], rf_match[csr_addr[2:1]]};
        else
          csr_rdata = 16'd0;
      end
    endcase
  end

  // The newer registers are read a clock later, which keeps the read path of the others short
  assign late_rdata = (late_addr == 2'd2) ? {3'd0, cfg_trap} :
                      (late_addr == 2'd3) ? cfg_tlim :
                      (late_addr == 2'd0) ? {10'd0, armed, cfg_2} : elapsed;

endmodule
