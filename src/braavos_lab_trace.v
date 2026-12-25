/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS lab: waveform recorder and player on one single-port memory.
 *
 * Both use the same words, so a recording can be edited and played back:
 *   {d, levels}  d = 1..255: the 8 channels take these levels d clocks after the previous level word
 *   {0, n}       n = 1..255: n * 255 more clocks pass first (several add up)
 *   {0, 0}       player only: end
 *
 * Recorder: one word per change. The long-gap word is written while the gap is still running and
 * overwritten as it grows, so a change never needs more than one write and changes on every single
 * clock are kept. Runs as a ring until the trigger, then stores `post` more words and stops.
 * Start, trigger, fault start and stop each force a word, which puts them on the time axis.
 *
 * Player: reads ahead into four words, so it also reaches one change per clock.
 * LW (width of d) is a parameter only so that proofs can use a small one.
 */
`default_nettype none

module braavos_lab_trace #(parameter AW = 10, parameter LW = 8) (
    input  wire          clk,
    input  wire          rst,

    input  wire [7:0]    probe,        // registered channel levels
    input  wire          rec_start,
    input  wire          rec_stop,
    input  wire          trig,         // trigger event (first one counts)
    input  wire          mark,         // force a word
    input  wire [AW-1:0] post,

    input  wire          play_load,    // fetch the first words
    input  wire          play_go,      // start; waits for the first words if they are not there yet
    input  wire          play_stop,    // stop and release the pins
    input  wire [AW-1:0] play_addr,
    input  wire [AW:0]   play_len,
    output reg  [7:0]    play_lev,
    output reg           play_drv,     // from the first level word until play_stop

    // Memory request for this clock; read data comes back two clocks later
    output wire          m_en,
    output wire          m_we,
    output wire [AW-1:0] m_addr,
    output wire [15:0]   m_wdata,
    input  wire [15:0]   m_rdata,

    output reg           recording,
    output reg           triggered,
    output reg           wrapped,
    output reg  [AW-1:0] wptr,
    output reg  [AW-1:0] trig_addr,
    output wire          rec_done,     // one-clock pulses
    output wire          play_done,
    output reg           play_on,      // loaded or running
    output reg           play_run
);
  localparam [LW-1:0] DMAX = {LW{1'b1}};
  localparam [7:0]    HMAX = {{(8-LW){1'b0}}, DMAX};

  // ------------------------------------------------------------------
  // Recorder
  // ------------------------------------------------------------------
  reg  [LW-1:0] lo;          // clocks since the last word, 1..DMAX
  reg  [7:0]    hi;          // full DMAX spans in the long-gap word being grown
  reg           hi_v;        // that word exists at wptr
  reg           first;
  reg  [7:0]    last;
  reg  [AW-1:0] left;

  wire trig_now = trig & ~triggered;
  wire put   = recording & ((probe != last) | first | trig_now | mark | rec_stop);
  wire span  = recording & ~put & (lo == DMAX);
  wire h_new = hi_v & (hi == HMAX);                       // long-gap word is full, start another
  wire step  = put ? hi_v : h_new;
  wire [AW-1:0] waddr  = wptr + {{(AW-1){1'b0}}, step};
  wire [7:0]    hi_nxt = h_new ? 8'd1 : hi + 8'd1;
  wire [1:0]    used   = put ? {hi_v, ~hi_v} : {1'b0, h_new};   // words finished in this clock
  // At the end of the count, or on a stop, everything written so far is complete. A gap word written
  // just before a change counts together with it, so a recording can hold one word more than asked.
  wire full    = triggered & (put | span) & (used != 2'd0) & (left <= {{(AW-2){1'b0}}, used});
  wire end_rec = full | (put & (rec_stop | (trig_now & (post == {AW{1'b0}}))));
  assign rec_done = end_rec;

  always @(posedge clk) begin
    if (rst) begin
      recording <= 1'b0; triggered <= 1'b0; wrapped <= 1'b0; first <= 1'b0;
      wptr <= {AW{1'b0}}; trig_addr <= {AW{1'b0}}; left <= {AW{1'b0}};
      lo <= {{(LW-1){1'b0}}, 1'b1}; hi <= 8'd0; hi_v <= 1'b0; last <= 8'd0;
    end else if (rec_start & ~play_on) begin
      recording <= 1'b1; triggered <= 1'b0; wrapped <= 1'b0; first <= 1'b1;
      wptr <= {AW{1'b0}}; trig_addr <= {AW{1'b0}};
      lo <= {{(LW-1){1'b0}}, 1'b1}; hi <= 8'd0; hi_v <= 1'b0;
    end else if (recording) begin
      first <= 1'b0;
      lo    <= (put | span) ? {{(LW-1){1'b0}}, 1'b1} : lo + {{(LW-1){1'b0}}, 1'b1};
      if (put) begin
        last <= probe; hi_v <= 1'b0; hi <= 8'd0;
        wptr <= waddr + {{(AW-1){1'b0}}, 1'b1};
        if (trig_now) begin triggered <= 1'b1; trig_addr <= waddr; end
      end else if (span) begin
        hi_v <= 1'b1; hi <= hi_nxt;
        wptr <= waddr + {{(AW-1){1'b0}}, end_rec};
      end
      if ((put | span) && waddr == {AW{1'b1}}) wrapped <= 1'b1;
      if (trig_now)                     left <= post;
      else if (triggered & (put | span)) left <= left - {{(AW-2){1'b0}}, used};
      if (end_rec) recording <= 1'b0;
    end
  end

  // ------------------------------------------------------------------
  // Player
  // ------------------------------------------------------------------
  reg  [AW-1:0] raddr;
  reg  [AW:0]   rleft;       // words still to fetch
  reg  [2:0]    credit;      // words requested and not used yet
  reg           v1, v2, go;
  reg  [LW-1:0] el;          // clocks since the last level word, 1..DMAX
  reg  [7:0]    spans;
  wire [15:0]   head;
  wire          f_empty, f_full;
  wire [2:0]    f_level;

  wire is_lev  = |head[15 -: LW];
  wire is_end  = ~is_lev & (head[7:0] == 8'd0);
  wire at_lev  = play_run & ~f_empty & is_lev & (head[15 -: LW] == el);
  wire at_span = play_run & ~f_empty & ~is_lev & ~is_end & (el == DMAX);
  wire pop     = at_lev | (at_span & (spans + 8'd1 == head[7:0]));
  wire issue   = play_on & (rleft != {(AW+1){1'b0}}) & ((credit != 3'd4) | pop) & ~play_stop;
  wire primed  = (rleft == {(AW+1){1'b0}} && !v1 && !v2) || f_full;
  assign play_done = play_run & ((~f_empty & is_end) | (f_empty & (credit == 3'd0) & (rleft == {(AW+1){1'b0}})));

  braavos_fifo u_ahead (.clk(clk), .rst(rst | play_load | play_stop), .push(v2), .wdata(m_rdata), .pop(pop),
                        .rdata(head), .empty(f_empty), .full(f_full), .level(f_level));

  always @(posedge clk) begin
    if (rst | play_stop) begin
      play_on <= 1'b0; play_run <= 1'b0; play_drv <= 1'b0; go <= 1'b0; play_lev <= 8'hFF;
      raddr <= {AW{1'b0}}; rleft <= {(AW+1){1'b0}}; credit <= 3'd0; v1 <= 1'b0; v2 <= 1'b0;
      el <= {{(LW-1){1'b0}}, 1'b1}; spans <= 8'd0;
    end else if (play_load & ~recording & ~rec_start) begin
      play_on <= 1'b1; play_run <= 1'b0; go <= play_go;
      raddr <= play_addr; rleft <= play_len; credit <= 3'd0; v1 <= 1'b0; v2 <= 1'b0;
      el <= {{(LW-1){1'b0}}, 1'b1}; spans <= 8'd0;
    end else if (play_on) begin
      v1 <= issue; v2 <= v1;
      if (issue) begin raddr <= raddr + {{(AW-1){1'b0}}, 1'b1}; rleft <= rleft - {{AW{1'b0}}, 1'b1}; end
      credit <= credit + {2'b00, issue} - {2'b00, pop};
      if (play_go) go <= 1'b1;
      if ((play_go | go) & primed & ~play_run) begin play_run <= 1'b1; go <= 1'b0; end
      if (play_run) begin
        el <= (at_lev | el == DMAX) ? {{(LW-1){1'b0}}, 1'b1} : el + {{(LW-1){1'b0}}, 1'b1};
        if (at_lev) begin play_lev <= head[7:0]; play_drv <= 1'b1; end
        if (pop) spans <= 8'd0; else if (at_span) spans <= spans + 8'd1;
      end
      if (play_done) begin play_on <= 1'b0; play_run <= 1'b0; v1 <= 1'b0; v2 <= 1'b0; end
    end
  end

  // ------------------------------------------------------------------
  // Memory port
  // ------------------------------------------------------------------
  assign m_en    = put | span | issue;
  assign m_we    = put | span;
  assign m_addr  = m_we ? waddr : raddr;
  assign m_wdata = put ? {lo, {(8-LW){1'b0}}, probe} : {8'd0, hi_nxt};

  wire _unused = &{f_level, 1'b0};
endmodule
