/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS learner, the head of RECALL behind the bit-engines' FIFOs. It shares the SRAM: every access asks
 * for the port (mem_req, mem_gnt) and data come two clocks later, because the SRAM's inputs are registered.
 * Byte level, after the "induction head" of language models. The SRAM holds a
 * verbatim trace. After every new word the head slides a K-word window over the whole trace,
 * beside the memory port, and finds the place whose past agrees with the present for the
 * longest stretch (the latest one on a tie). The word that followed there is the prediction.
 *
 * Most words do not need the scan. When one place matched longer than every other and the new
 * word is the one it predicted, the next word of that place is the answer: one read, 5 clocks.
 * No other place can have caught up, so this is still the longest match, now without the K-word
 * limit. A surprise, a tie or the end of the trace starts a full scan.
 *
 * The end of the trace is a place too, but nothing is known to follow there. If the past ends like
 * the present for longer than it agrees anywhere else, the head has never heard what comes next
 * and says nothing, instead of going on from a shorter match.
 *
 *   learn: append each new word to the trace.    speak: hand predictions of our own voice to
 *   a lane's transmit queue, and count the ones that the wires then contradict.
 *
 * Trace word: [7:0] byte, [10:8] mark name, [12:11] voice, [13] byte is a wildcard (host only).
 * Nothing is said when the best match is shorter than minm, or, in strict mode, when two
 * equally good places disagree.
 */
`default_nettype none

module braavos_learn #(parameter K = 8, parameter AW = 9) (
    input  wire          clk,
    input  wire          rst,
    input  wire          learn, speak, strict,
    input  wire [3:0]    minm,
    input  wire          start,           // speak was just switched on: fresh context
    input  wire          half,            // only half of the memory is the trace
    input  wire          in_valid,        // only while in_ready
    output wire          in_ready,
    input  wire [12:0]   in_word,
    input  wire          touched,         // the host changed the trace
    input  wire          len_we,
    input  wire [AW:0]   len_wdata,
    output reg  [AW:0]   len,

`ifdef FORMAL
    output wire          f_fast,
`endif
    output wire          mem_req, mem_we,
    input  wire          mem_gnt,
    output wire [AW-1:0] mem_addr,
    output wire [15:0]   mem_wdata,
    input  wire [15:0]   mem_q,           // two clocks after the grant

    output reg           done,            // one clock: the result below is final
    output reg           pred_valid,      // long enough and not ambiguous
    output reg  [12:0]   pred,
    input  wire          pred_own,        // the prediction is one we would speak
    output reg  [3:0]    best,
    output reg           ambiguous,
    output reg  [7:0]    mispredicts,
    output wire          busy
);
  wire [AW:0] FULL = half ? {2'b01, {(AW-1){1'b0}}} : {1'b1, {AW{1'b0}}};
  reg  [13:0] ctx [0:K-1];                // {present, word}; [0] is the newest
  reg  [14:0] win [0:K-1];                // {present, wildcard, word}
  reg  [AW:0] rd;
  reg         reading, a_v, q_v, c_v;     // address phase, SRAM, data phase, compare phase
  reg         wr_pend;
  reg         armed;                      // a prediction is waiting for the next word
  reg  [12:0] c_word;
  reg  [3:0]  c_m;
  reg         c_last, q_last, a_last;
  reg         c_end, q_end, a_end;               // this place is the end of the trace
  reg  [AW-1:0] a_pos, q_pos, c_pos, pos;        // where each word came from; pos: the prediction
  reg         c_wild, wild;
  reg         uniq;                       // no other place matches as long as this one
  reg         hold;                       // the search is finished and the trace unchanged
  reg         fast;                       // following the last match instead of scanning
  reg  [3:0]  fast_m;

  // length of the agreement between the window and the context, newest word first
  wire [K-1:0] eq;
  genvar i;
  generate
    for (i = 0; i < K; i = i + 1) begin : g_eq
      assign eq[i] = (win[i][14] == ctx[i][13]) &&
                     (!win[i][14] || (win[i][12:8] == ctx[i][12:8] &&
                                      (win[i][13] || win[i][7:0] == ctx[i][7:0])));
    end
  endgenerate
  integer k, e;                           // k: clocked block, e: here
  reg       run_on;
  reg [3:0] mlen;
  always @* begin
    run_on = 1'b1; mlen = 4'd0;
    for (e = 0; e < K; e = e + 1) begin
      run_on = run_on & eq[e];
      mlen   = mlen + {3'd0, run_on};
    end
  end

  // the length after this clock: a word that is being written now already takes its place
  wire [AW:0] len_next = len_we ? (len_wdata > FULL ? FULL : len_wdata) : wr_done ? len + 1'b1 : len;
  wire wr_done = wr_pend & mem_gnt;
  wire step    = reading & ~wr_pend & mem_gnt;
  assign in_ready = ~wr_pend;
  wire room = (len_next != FULL);
  assign busy      = wr_pend | reading | a_v | q_v | c_v;
  assign mem_we    = wr_pend;
  assign mem_req   = wr_pend | reading;
  assign mem_addr  = wr_pend ? len[AW-1:0] : rd[AW-1:0];
  wire as_said = in_word[12:8] == pred[12:8] && (wild || in_word[7:0] == pred[7:0]);
  wire follow  = hold && uniq && as_said && !learn && !touched && !len_we && !start &&
                 ({1'b0, pos} + 1'b1 != len);
  wire at_end  = (rd == len);           // the end takes one more clock; what is read there is not used
  wire last_rd = fast || at_end;
  assign mem_wdata = {3'd0, ctx[0][12:0]};

  // best-so-far including the entry in the compare phase
  wire        take  = c_v && !c_end && (c_m >= best);
  wire [3:0]  best1 = take ? c_m : best;
  wire [12:0] pred1 = take ? c_word : pred;
  wire        amb1  = (!c_v || c_end) ? ambiguous : (c_m > best) ? 1'b0
                    : (c_m == best) ? (ambiguous | (seen && c_word != pred)) : ambiguous;
  wire        open  = c_end && c_m > best; // the longest match is the end: what follows is not known
  reg         seen;                       // at least one place was compared

  always @(posedge clk) begin
    done <= 1'b0;
    if (rst) begin
      len <= 0; wr_pend <= 1'b0; reading <= 1'b0; a_v <= 1'b0; a_last <= 1'b0; a_end <= 1'b0; a_pos <= 0; q_v <= 1'b0; c_v <= 1'b0; armed <= 1'b0;
      pred_valid <= 1'b0; mispredicts <= 8'd0; best <= 4'd0; ambiguous <= 1'b0; seen <= 1'b0;
      pred <= 13'd0; rd <= 0; q_last <= 1'b0; c_last <= 1'b0; q_end <= 1'b0; c_end <= 1'b0; c_word <= 13'd0; c_m <= 4'd0;
      q_pos <= 0; c_pos <= 0; pos <= 0; c_wild <= 1'b0; wild <= 1'b0; uniq <= 1'b0; hold <= 1'b0;
      fast <= 1'b0; fast_m <= 4'd0;
      for (k = 0; k < K; k = k + 1) begin ctx[k] <= 14'd0; win[k] <= 15'd0; end
    end else begin
      len <= len_next;
      // scan pipeline: address, data and window shift, compare
      if (step) begin
        rd <= rd + 1'b1;
        if (last_rd) reading <= 1'b0;
      end
      a_v    <= step;
      a_last <= step && last_rd;
      a_end  <= step && at_end && !fast;
      a_pos  <= rd[AW-1:0];
      q_v    <= a_v;
      q_last <= a_last;
      q_end  <= a_end;
      q_pos  <= a_pos;
      if (q_v) begin
        win[0] <= {1'b1, mem_q[13:0]};
        for (k = 1; k < K; k = k + 1) win[k] <= win[k-1];
        c_word <= mem_q[12:0];
        c_wild <= mem_q[13];
        c_pos  <= q_pos;
        c_m    <= fast ? fast_m : mlen;   // window before this word against the context
      end
      c_v    <= q_v;
      c_last <= q_last;
      c_end  <= q_end;
      if (c_v && !c_end) begin best <= best1; pred <= pred1; ambiguous <= amb1; seen <= 1'b1; end
      if (take) begin pos <= c_pos; wild <= c_wild; uniq <= !seen || c_m > best; end
      if (c_v && c_last) begin
        done       <= 1'b1;
        hold       <= 1'b1;
        pred_valid <= (best1 >= minm) && !(strict && amb1) && !open;
        armed      <= (best1 >= minm) && !(strict && amb1) && !open;
      end
      if (touched || len_we || learn) hold <= 1'b0;
      if (wr_done) wr_pend <= 1'b0;

      // a new word always wins: the old scan is about a context that no longer holds
      if (in_valid || start) begin
        for (k = 0; k < K; k = k + 1) win[k] <= 15'd0;
        if (start) for (k = 0; k < K; k = k + 1) ctx[k] <= 14'd0;
        if (in_valid) ctx[0] <= {1'b1, in_word};  // also the first word of a fresh context
        if (!start) begin
          for (k = 1; k < K; k = k + 1) ctx[k] <= ctx[k-1];
          if (armed && pred_own && !as_said && mispredicts != 8'hFF) mispredicts <= mispredicts + 8'd1;
        end
        done <= 1'b0; armed <= 1'b0; pred_valid <= 1'b0; best <= 4'd0; ambiguous <= 1'b0; seen <= 1'b0;
        hold <= 1'b0; uniq <= 1'b0; fast <= follow;
        fast_m <= (best == K) ? K : best + 4'd1;
        rd <= follow ? pos + 1'b1 : 0; a_v <= 1'b0; a_last <= 1'b0; a_end <= 1'b0; q_v <= 1'b0; c_v <= 1'b0; q_last <= 1'b0; c_last <= 1'b0;
        q_end <= 1'b0; c_end <= 1'b0;
        reading <= (len != 0) && !learn;
        wr_pend <= in_valid && learn && room;
      end
    end
  end

`ifdef FORMAL
  assign f_fast = fast;
`endif
endmodule
