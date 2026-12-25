/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS lab: registers, trace memory, event list, and the wiring between the recorder/player
 * (braavos_lab_trace), the two event sequencers (braavos_lab_seq) and the fault injector
 * (braavos_lab_fault). See docs/lab.md.
 *
 * After reset it is inert: the pins pass through unchanged and the memory is plain bus memory.
 */
`default_nettype none

module braavos_lab (
    input  wire        clk,
    input  wire        rst,

    // Registers, offsets 0..31 at CSR 0xC0. Reads take the address one clock late.
    input  wire        csr_we,
    input  wire [4:0]  csr_addr,
    input  wire [15:0] csr_wdata,
    output reg  [15:0] csr_rdata_q,     // for the address of the previous clock

    // Trace memory on the shared bus, 1024 x 16
    input  wire        mem_req,
    input  wire        mem_host,        // the host asks (it cannot wait, so a clash is dropped and flagged)
    input  wire        mem_we,
    input  wire [9:0]  mem_addr,
    input  wire [15:0] mem_wdata,
    output wire        mem_busy,        // recorder or player uses the memory in this clock
    output wire [15:0] mem_rdata,       // two clocks after the request

    // What can be recorded and what can trigger
    input  wire [31:0] src,             // pin sources, all as old as the synchronised inputs
    input  wire [3:0]  ev_data, ev_stuff, ev_rx,       // bit strobes from the engines
    input  wire [3:0]  l_err, l_coll, l_rflx,          // engine flags
    input  wire        timer_wrap,

    // Pins: crossbar side and pad side
    input  wire [13:0] in_out, in_oe, in_od,
    output wire [13:0] out, oe,
    output wire [3:0]  flip, bad_stuff,

    output wire        fault_on,
    output wire        play_on,
    output wire        irq
);
  // ------------------------------------------------------------------
  // Registers
  // ------------------------------------------------------------------
  reg  [4:0]  sel [0:7];
  reg  [15:0] ma_lev, ma_edge, mb_lev, mb_edge;
  reg  [11:0] rs_cfg, fs_cfg;
  reg  [15:0] rs_n, rs_d, fs_n, fs_d, f_width;
  reg  [9:0]  post, p_addr;
  reg  [10:0] p_len;
  reg  [5:0]  f_act;
  reg  [13:0] f_pins, p_pins;
  reg  [7:0]  p_od;
  reg  [2:0]  irq_en;
  reg  [7:0]  cmd;
  reg         s_rec, s_play, s_fault, s_lost;
  reg  [7:0]  f_count;

  integer i;
  always @(posedge clk) begin
    cmd <= 8'd0;
    if (rst) begin
      for (i = 0; i < 8; i = i + 1) sel[i] <= 5'd0;
      ma_lev <= 16'd0; ma_edge <= 16'd0; mb_lev <= 16'd0; mb_edge <= 16'd0;
      rs_cfg <= 12'd0; rs_n <= 16'd0; rs_d <= 16'd0; fs_cfg <= 12'd0; fs_n <= 16'd0; fs_d <= 16'd0;
      post <= 10'd0; p_addr <= 10'd0; p_len <= 11'd0; p_pins <= 14'd0; p_od <= 8'd0;
      f_act <= 6'd0; f_pins <= 14'd0; f_width <= 16'd0; irq_en <= 3'd0;
    end else if (csr_we) begin
      case (csr_addr)
        5'd0:  cmd <= csr_wdata[7:0];
        5'd3:  post <= csr_wdata[9:0];
        5'd4:  begin sel[0] <= csr_wdata[4:0]; sel[1] <= csr_wdata[12:8]; end
        5'd5:  begin sel[2] <= csr_wdata[4:0]; sel[3] <= csr_wdata[12:8]; end
        5'd6:  begin sel[4] <= csr_wdata[4:0]; sel[5] <= csr_wdata[12:8]; end
        5'd7:  begin sel[6] <= csr_wdata[4:0]; sel[7] <= csr_wdata[12:8]; end
        5'd8:  ma_lev  <= csr_wdata;
        5'd9:  ma_edge <= csr_wdata;
        5'd10: mb_lev  <= csr_wdata;
        5'd11: mb_edge <= csr_wdata;
        5'd12: rs_cfg  <= csr_wdata[11:0];
        5'd13: rs_n    <= csr_wdata;
        5'd14: rs_d    <= csr_wdata;
        5'd16: fs_cfg  <= csr_wdata[11:0];
        5'd17: fs_n    <= csr_wdata;
        5'd18: fs_d    <= csr_wdata;
        5'd19: f_act   <= csr_wdata[5:0];
        5'd20: f_pins  <= csr_wdata[13:0];
        5'd21: f_width <= csr_wdata;
        5'd24: p_addr  <= csr_wdata[9:0];
        5'd25: p_len   <= csr_wdata[10:0];
        5'd26: p_pins  <= csr_wdata[13:0];
        5'd27: p_od    <= csr_wdata[7:0];
        5'd28: irq_en  <= csr_wdata[2:0];
        default: ;
      endcase
    end
  end

  // Commands, one clock after the write. A stop also cancels what is armed.
  wire c_rec    = cmd[0], c_rec_stop = cmd[1], c_load = cmd[2], c_go = cmd[3], c_play_stop = cmd[4];
  wire c_arm    = cmd[5], c_clear = cmd[6], c_soft = cmd[7];

  // ------------------------------------------------------------------
  // Channels and events
  // ------------------------------------------------------------------
  reg  [7:0]  p_q, p_d;
  integer k;
  always @(posedge clk) begin
    for (k = 0; k < 8; k = k + 1) p_q[k] <= src[sel[k]];
    p_d <= p_q;
  end

  wire hit_a, hit_b;
  braavos_lab_match u_ma (.clk(clk), .p(p_q), .p_d(p_d), .cfg_lev(ma_lev), .cfg_edge(ma_edge), .hit(hit_a));
  braavos_lab_match u_mb (.clk(clk), .p(p_q), .p_d(p_d), .cfg_lev(mb_lev), .cfg_edge(mb_edge), .hit(hit_b));

  wire f_start, f_stop, rec_trig;
  reg  [30:0] evq;                      // events 1..31, registered; matcher hits are registers already
  reg  [3:0]  err_d, coll_d, rflx_d;
  always @(posedge clk) begin
    err_d <= l_err; coll_d <= l_coll; rflx_d <= l_rflx;
    evq <= rst ? 31'd0 : {l_rflx & ~rflx_d, l_coll & ~coll_d, l_err & ~err_d, ev_rx, ev_stuff, ev_data,
                          f_stop, timer_wrap, rec_trig, f_start, c_soft, 2'b00};
  end
  wire [31:0] ev = {evq[30:2], hit_b, hit_a, 1'b1};

  // ------------------------------------------------------------------
  // Fault injector
  // ------------------------------------------------------------------
  wire f_fire, f_armed;
  braavos_lab_seq u_fseq (.clk(clk), .rst(rst), .ev(ev), .arm(c_arm), .disarm(c_clear),
                          .cfg(fs_cfg), .n(fs_n), .d(fs_d), .fire(f_fire), .armed(f_armed));

  // The player takes a pin over from the engines; faults apply on top
  wire [7:0]  play_lev;
  wire        play_drv, play_run;
  wire [13:0] x_out, x_oe, x_od;
  genvar g;
  generate
    for (g = 0; g < 14; g = g + 1) begin : g_play
      wire mine = play_drv & p_pins[g];
      assign x_od[g]  = mine ? p_od[g % 8] : in_od[g];
      assign x_out[g] = mine ? (~p_od[g % 8] & play_lev[g % 8]) : in_out[g];
      assign x_oe[g]  = mine ? (~p_od[g % 8] | ~play_lev[g % 8]) : in_oe[g];
    end
  endgenerate

  braavos_lab_fault u_fault (
      .clk(clk), .rst(rst), .fire(f_fire), .clear(c_clear), .act(f_act), .pins(f_pins), .width(f_width),
      .used_data(ev_data), .used_stuff(ev_stuff),
      .in_out(x_out), .in_oe(x_oe), .in_od(x_od), .out(out), .oe(oe),
      .flip(flip), .bad_stuff(bad_stuff), .active(fault_on), .start(f_start), .stop(f_stop)
  );

  // ------------------------------------------------------------------
  // Recorder and player
  // ------------------------------------------------------------------
  wire        rs_armed, rs_fire;
  wire        recording, triggered, wrapped, rec_done, play_done;
  wire [9:0]  wptr, trig_addr, t_addr;
  wire        t_en, t_we;
  wire [15:0] t_wdata, sram_dout;

  braavos_lab_seq u_rseq (.clk(clk), .rst(rst), .ev(ev), .arm(c_rec), .disarm(c_rec_stop | rec_done),
                          .cfg(rs_cfg), .n(rs_n), .d(rs_d), .fire(rs_fire), .armed(rs_armed));
  assign rec_trig = rs_fire & recording;
  // Registered: the end of a coded fault depends on the engine's whole decode path, and a write to
  // the trace memory holds off the byte-engine's bus grant in the same clock
  reg mark;
  always @(posedge clk) mark <= (f_start | f_stop) & ~rst;

  braavos_lab_trace #(.AW(10), .LW(8)) u_trace (
      .clk(clk), .rst(rst), .probe(p_q),
      .rec_start(c_rec), .rec_stop(c_rec_stop), .trig(rs_fire), .mark(mark), .post(post),
      .play_load(c_load), .play_go(c_go | (f_start & f_act[5])), .play_stop(c_play_stop),
      .play_addr(p_addr), .play_len(p_len), .play_lev(play_lev), .play_drv(play_drv),
      .m_en(t_en), .m_we(t_we), .m_addr(t_addr), .m_wdata(t_wdata), .m_rdata(sram_dout),
      .recording(recording), .triggered(triggered), .wrapped(wrapped), .wptr(wptr), .trig_addr(trig_addr),
      .rec_done(rec_done), .play_done(play_done), .play_on(play_on), .play_run(play_run)
  );

  // ------------------------------------------------------------------
  // Trace memory: the recorder and player come first, the bus gets every other clock
  // ------------------------------------------------------------------
  assign mem_busy = t_en;
  reg         s_men, s_wen;
  reg  [9:0]  s_addr;
  reg  [15:0] s_din;
  always @(posedge clk) begin
    if (rst) begin
      s_men <= 1'b0; s_wen <= 1'b0; s_addr <= 10'd0; s_din <= 16'd0;
    end else begin
      s_men  <= t_en | mem_req;
      s_wen  <= t_en ? t_we : (mem_req & mem_we);
      s_addr <= t_en ? t_addr : mem_addr;
      s_din  <= t_en ? t_wdata : mem_wdata;
    end
  end
  assign mem_rdata = sram_dout;

  RM_IHPSG13_1P_1024x16_c2_bm_bist trace_sram (
      .A_CLK      (clk),
      .A_MEN      (s_men),
      .A_WEN      (s_wen),
      .A_REN      (~s_wen),
      .A_ADDR     (s_addr),
      .A_DIN      (s_din),
      .A_DLY      (1'b1),
      .A_DOUT     (sram_dout),
      .A_BM       (16'hFFFF),
      .A_BIST_CLK (1'b0),
      .A_BIST_EN  (1'b0),
      .A_BIST_MEN (1'b0),
      .A_BIST_WEN (1'b0),
      .A_BIST_REN (1'b0),
      .A_BIST_ADDR(10'd0),
      .A_BIST_DIN (16'd0),
      .A_BIST_BM  (16'd0)
  );

  // ------------------------------------------------------------------
  // Status
  // ------------------------------------------------------------------
  always @(posedge clk) begin
    if (rst) begin
      s_rec <= 1'b0; s_play <= 1'b0; s_fault <= 1'b0; s_lost <= 1'b0; f_count <= 8'd0;
    end else begin
      if (rec_done) s_rec <= 1'b1; else if (c_rec | (csr_we && csr_addr == 5'd1 && csr_wdata[0])) s_rec <= 1'b0;
      if (play_done) s_play <= 1'b1; else if (c_load | (csr_we && csr_addr == 5'd1 && csr_wdata[1])) s_play <= 1'b0;
      if (f_start) s_fault <= 1'b1; else if (c_arm | (csr_we && csr_addr == 5'd1 && csr_wdata[2])) s_fault <= 1'b0;
      if (mem_req & mem_host & mem_busy) s_lost <= 1'b1;
      else if (csr_we && csr_addr == 5'd1 && csr_wdata[3]) s_lost <= 1'b0;
      if (f_start) f_count <= f_count + 8'd1;
      else if (csr_we && csr_addr == 5'd1 && csr_wdata[2]) f_count <= 8'd0;
    end
  end
  assign irq = |({s_fault, s_play, s_rec} & irq_en);

  // Only what software cannot know is readable; settings are write-only
  reg [2:0] ra;
  always @(posedge clk) ra <= {csr_addr[4], csr_addr[1:0]};
  always @* begin
    case (ra)
      3'd0:    csr_rdata_q = {3'd0, rs_armed, f_armed, fault_on, play_run, play_on, wrapped, triggered,
                              recording, 1'b0, s_lost, s_fault, s_play, s_rec};
      3'd1:    csr_rdata_q = {6'd0, wptr};
      3'd2:    csr_rdata_q = {6'd0, trig_addr};
      3'd3:    csr_rdata_q = {8'd0, p_q};
      default: csr_rdata_q = {8'd0, f_count};
    endcase
  end
endmodule
