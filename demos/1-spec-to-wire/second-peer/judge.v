// SPDX-License-Identifier: Apache-2.0
// A second judge for the Loft bus, written from SPEC.md alone (NOTES.md lists every reading it chose).
//
//   judge #(.ADDR(4'h5)) j (.line(line), .pull(pull));      line = pull-up, low while anybody pulls
//
// It plays the controller, and at times a second sensor. It prints "DONE right asked" as its last line.
// Plusargs: +ADDR=<hex> +N=<requests> +SEED=<n> +START_US=<n> +SHOW=<failures to print>
`timescale 1ns/1ps
module judge #(
    parameter [3:0] ADDR     = 4'h5,   // the page does not say which address the sensor has
    parameter       N        = 2000,
    parameter       SEED     = 1,
    parameter       START_US = 100,    // time the sensor gets to wake up
    parameter       FINISH   = 1
) (input wire line, output reg pull);

  // ---- the page's numbers, in ns ----
  localparam real BIT = 2000.0, LOW1 = 500.0, LOW0 = 1250.0, MLOW = 2500.0, MARK = 3500.0;
  localparam real EDGE = 100.0, RATE = 0.03, EPS = 1.0;      // EPS: rounding, not mercy
  localparam [6:0] REQ = 7'b1111111, ANS = 7'b0101010;

  // ---- kinds of request ----
  localparam READ = 0, WRITE = 1, BADCHK = 2, ANSCHK = 3, OTHER = 4, NEIGHBOUR = 5,
             CUTQUIET = 6, CUTMARK = 7, NOMARK = 8, KINDS = 9;
  // ---- reasons for a failure ----
  localparam OK = 0, SPOKE = 1, NONE = 2, SHAPE = 3, WHEN = 4, TIMING = 5, CHECK = 6, VALUE = 7, WHYS = 8;

  integer seed, n, total, show, start_us, i;
  reg [3:0] me;
  integer asked [0:KINDS-1], right [0:KINDS-1], why_n [0:WHYS-1], style_a [0:3], style_r [0:3];

  // ---------------------------------------------------------------- random numbers
  function integer below(input integer m);                   // 0 .. m-1
    below = $unsigned($random(seed)) % m;
  endfunction
  function real between(input real a, input real b);
    between = a + (b - a) * (below(1000001) / 1000000.0);
  endfunction

  // ---------------------------------------------------------------- check bits: x^7 + x^3 + 1
  function [6:0] check(input [6:0] start, input [15:0] d);
    integer k; reg [6:0] c;
    begin
      c = start;
      for (k = 15; k >= 0; k = k - 1) c = {c[5:0], 1'b0} ^ ((c[6] ^ d[k]) ? 7'b0001001 : 7'b0);
      check = c;
    end
  endfunction

  // ---------------------------------------------------------------- the ear: notes every edge it did not make
  reg     foul;                                              // somebody pulled when nobody may
  reg     listening;
  integer nf, nr;
  real    f [0:63], r [0:63];
  real    lastedge;
  wire    low = (line !== 1'b1);                             // x and z count as low
  always @(posedge low) if (!pull) begin
    if (!listening) foul = 1;
    else begin if (nf < 64) f[nf] = $realtime; nf = nf + 1; lastedge = $realtime; end
  end
  always @(negedge low) if (listening && nf > 0) begin
    if (nr < 64) r[nr] = $realtime; nr = nr + 1; lastedge = $realtime;
  end
  always @(negedge pull) begin #(EDGE) if (!pull && low && !(listening && nf > 0)) foul = 1; end

  // ---------------------------------------------------------------- the mouth
  integer style;                                             // 0 exact, 1 rate only, 2 rate and jitter, 3 corners
  real    rate, t, fell, tend;                               // t: when the next symbol begins
  integer corner;
  task at(input real when_);
    if (when_ > $realtime) #(when_ - $realtime);
  endtask
  task new_sender;
    begin
      style = below(4); corner = below(4);
      case (style)
        0: rate = 1.0;
        2: rate = between(1.0 - RATE, 1.0 + RATE);
        default: rate = below(2) ? 1.0 - RATE : 1.0 + RATE;
      endcase
    end
  endtask
  // Falls stay within 50 ns and rises within 100 ns of their places, and a low within 100 ns of its length:
  // that is inside the page whichever way rule 9 is read.
  task symbol(input real lo, input real len, input isone);
    real a, b;
    begin
      a = 0.0; b = 0.0;
      if (style == 2) begin
        a = between(-50.0, 50.0);
        b = a + between(-99.0, 99.0);
        if (b > 99.0) b = 99.0;
        if (b < -99.0) b = -99.0;
      end
      if (style == 3) case (corner)
        0: b = 99.0;
        1: b = -99.0;
        2: b = isone ? 99.0 : -99.0;                         // a 1 and a 0 as alike as the page allows
        3: b = isone ? -99.0 : 99.0;                         // a 0 and a mark as alike as the page allows
      endcase
      at(t + a); pull = 1; fell = $realtime;
      at(t + lo * rate + b); pull = 0;
      t = t + len * rate;
    end
  endtask
  task say(input mark, input [22:0] m, input integer first, input integer count);
    integer k;
    begin
      if (mark) symbol(MLOW, MARK, 0);
      for (k = first; k < first + count; k = k + 1)
        symbol(m[22-k] ? LOW1 : LOW0, BIT, m[22-k]);
      tend = t;
    end
  endtask

  // ---------------------------------------------------------------- what the sensor should hold
  reg [15:0] regs [0:7];
  reg        know_lo [0:7], know_hi [0:7];                   // the page does not give the first contents
  reg [15:0] first_seen [0:7];
  integer    wraps;

  // ---------------------------------------------------------------- hear an answer
  integer why;
  reg [15:0] got;
  integer ongrid, inbit, answers;
  real    when_min, when_max, rate_min, rate_max, low1_min, low1_max, low0_min, low0_max;

  task ear_open; begin nf = 0; nr = 0; lastedge = $realtime; listening = 1; end endtask

  task wait_answer;                                          // returns when it is over, or will not come
    reg going;
    begin
      going = 1;
      while (going) begin
        #20;
        if (nf == 0) going = ($realtime < fell + 22000.0);
        else if (nr >= 24 && nf == nr) going = 0;
        else if ($realtime > lastedge + 5000.0) going = 0;   // stopped, or holds the wire
        else if ($realtime > f[0] + 90000.0) going = 0;
      end
    end
  endtask

  task narrow(inout real lo, inout real hi, input real d, input real nominal);
    begin
      if ((d - EDGE - EPS) / nominal > lo) lo = (d - EDGE - EPS) / nominal;
      if ((d + EDGE + EPS) / nominal < hi) hi = (d + EDGE + EPS) / nominal;
    end
  endtask

  task judge_answer(input wr, input [2:0] rg, input [7:0] val);
    integer k, s; real lo, hi, d, a, b, place, sc; reg [22:0] m; reg fits; reg [15:0] want;
    begin
      why = OK; got = 16'hxxxx;
      if (nf == 0) why = NONE;
      else if (nf != 24 || nr != 24) why = SHAPE;
      else begin
        for (k = 1; k < 24; k = k + 1) m[23-k] = (r[k] - f[k]) < 875.0;
        got = m[22:7];
        // every edge, with one rate for the whole answer; a bit is measured from its own fall
        lo = 1.0 - RATE; hi = 1.0 + RATE;
        narrow(lo, hi, r[0] - f[0], MLOW);
        narrow(lo, hi, f[1] - f[0], MARK);
        for (k = 1; k < 24; k = k + 1) begin
          d = r[k] - f[k];
          narrow(lo, hi, d, m[23-k] ? LOW1 : LOW0);
          if (k < 23) narrow(lo, hi, f[k+1] - f[k], BIT);
          if (m[23-k]) begin if (d < low1_min) low1_min = d; if (d > low1_max) low1_max = d; end
          else         begin if (d < low0_min) low0_min = d; if (d > low0_max) low0_max = d; end
        end
        // and again with places counted from the start of the message, so that a rate more than 3 % off adds up
        fits = 0;
        for (s = 0; s <= 120 && !fits; s = s + 1) begin
          sc = 0.97 + s * 0.0005; a = -1.0e12; b = 1.0e12;
          for (k = 0; k < 24; k = k + 1) begin
            place = (k == 0) ? 0.0 : (MARK + (k-1) * BIT) * sc;
            if (f[k] - f[0] - place - EDGE - EPS > a) a = f[k] - f[0] - place - EDGE - EPS;
            if (f[k] - f[0] - place + EDGE + EPS < b) b = f[k] - f[0] - place + EDGE + EPS;
            place = place + sc * (k == 0 ? MLOW : m[23-k] ? LOW1 : LOW0);
            if (r[k] - f[0] - place - EDGE - EPS > a) a = r[k] - f[0] - place - EDGE - EPS;
            if (r[k] - f[0] - place + EDGE + EPS < b) b = r[k] - f[0] - place + EDGE + EPS;
          end
          fits = (a <= b);
        end
        answers = answers + 1; if (fits) ongrid = ongrid + 1; if (lo <= hi) inbit = inbit + 1;
        d = f[0] - fell;
        if (d < when_min) when_min = d; if (d > when_max) when_max = d;
        sc = (f[23] - f[0]) / (MARK + 22 * BIT);
        if (sc < rate_min) rate_min = sc; if (sc > rate_max) rate_max = sc;

        if (m[6:0] !== check(ANS, m[22:7])) why = CHECK;
        else begin
          want = regs[rg];
          if (wr) want = {want[15:8] + 8'd1, val};
          if ((know_hi[rg] && got[15:8] !== want[15:8]) || ((wr || know_lo[rg]) && got[7:0] !== want[7:0]))
            why = VALUE;
          else if (wr && got[15:8] == 8'd0 && know_hi[rg]) wraps = wraps + 1;
          if (!know_hi[rg]) first_seen[rg] = {wr ? got[15:8] - 8'd1 : got[15:8], know_lo[rg] || !wr ? got[7:0] : 8'hxx};
          regs[rg] = got;                                    // one mistake is counted once
          know_lo[rg] = 1; know_hi[rg] = 1;
        end
        if (why == OK && (lo > hi || !fits)) why = TIMING;
        if (why == OK && (d < 8000.0 - EPS || d > 12000.0 + EPS)) why = WHEN;
      end
      // An answer that could not be read leaves the register in doubt after a write.
      if (why == NONE || why == SHAPE || why == CHECK) if (wr) begin know_lo[rg] = 0; know_hi[rg] = 0; end
    end
  endtask

  // ---------------------------------------------------------------- one request
  reg forced = 0; reg [2:0] forced_reg = 0;                  // the last reads name their register
  integer kind, k, cut, hot, split_answers;
  reg [15:0] d16; reg [6:0] c7; reg [22:0] msg; reg [15:0] nd; reg whole; integer asked_style;
  reg [8*10:1] kname, wname;

  task names(input integer kk, input integer ww);
    begin
      case (kk) READ: kname = "read"; WRITE: kname = "write"; BADCHK: kname = "bad check"; ANSCHK: kname = "ans check";
        OTHER: kname = "other addr"; NEIGHBOUR: kname = "neighbour"; CUTQUIET: kname = "cut, quiet";
        CUTMARK: kname = "cut, mark"; default: kname = "no mark"; endcase
      case (ww) OK: wname = "right"; SPOKE: wname = "spoke"; NONE: wname = "no answer"; SHAPE: wname = "edge count";
        WHEN: wname = "when"; TIMING: wname = "timing"; CHECK: wname = "check"; default: wname = "value"; endcase
    end
  endtask

  task request(input integer want_kind);
    begin
      kind = want_kind;
      new_sender;
      d16 = $random(seed);
      if (below(16) == 0) d16[7:0] = 8'h00;
      if (below(16) == 0) d16[7:0] = 8'hff;
      d16[15:12] = me;
      case (kind)
        READ:  d16[11] = 0;
        WRITE: d16[11] = 1;
        OTHER, NEIGHBOUR: if (below(3) == 0) d16[15:12] = me ^ (4'd1 << below(4));
                          else d16[15:12] = me + 1 + below(15);
        default: d16[11] = (below(4) != 0);                  // a write does more harm
      endcase
      if (kind == WRITE && below(4) != 0) d16[10:8] = hot;   // one register gets most writes, to pass 255
      if (forced) d16[10:8] = forced_reg;
      c7 = check(REQ, d16);
      if (kind == BADCHK) case (below(3))
        0: c7 = c7 ^ (7'd1 << below(7));
        1: c7 = c7 ^ (1 + below(127));
        2: d16[11:0] = d16[11:0] ^ (12'd1 << below(12));
      endcase
      if (kind == ANSCHK) c7 = check(ANS, d16);
      msg = {d16, c7};

      foul = 0;
      asked_style = style; style_a[style] = style_a[style] + 1; asked[kind] = asked[kind] + 1;
      if (t < $realtime + 60.0) t = $realtime + 60.0;        // room for an early first edge
      case (kind)
        CUTQUIET, CUTMARK: begin
          cut = (below(4) == 0) ? 22 : (below(6) == 0) ? 0 : below(23);
          say(1, msg, 0, cut);
        end
        NOMARK: begin t = t + 20700.0; say(0, msg, 0, 23); end  // after a rest, so that it cannot pass for more of the last message
        default: say(1, msg, 0, 23);
      endcase

      why = OK;
      case (kind)
        READ, WRITE: begin
          ear_open; wait_answer; judge_answer(d16[11], d16[10:8], d16[7:0]);
          t = (nf > 0) ? f[nf > 64 ? 63 : nf-1] + 2200.0 : fell + 23000.0;
          if (nf > 24) t = lastedge + 2200.0;
        end
        NEIGHBOUR: begin                                     // the judge answers as another sensor
          t = fell + between(8050.0, 11950.0);
          new_sender;
          nd = $random(seed);
          if (below(2)) nd[15:11] = {me, 1'b1};              // looks like a write to the sensor under test
          say(1, {nd, check(ANS, nd)}, 0, 23);
          t = fell + 2200.0;
        end
        CUTMARK: ;                                           // the next mark falls where the next bit would
        default: t = tend + 20700.0;
      endcase
      if (kind != CUTMARK) begin
        case (below(8))
          0, 1, 2: ;                                         // as soon as the page allows
          7: t = t + between(0.0, 300000.0);
          default: t = t + between(0.0, 20000.0);
        endcase
        // a sensor that will not let go of the wire must not stop the judge
        at(t - 60.0);
        for (k = 0; k < 200 && low; k = k + 1) begin foul = 1; #1000; end
      end else at(t - 60.0);
      listening = 0;
      if (kind == READ || kind == WRITE) if (nf > 24 && why == OK) why = SHAPE;
      if (foul && why == OK) why = SPOKE;

      total = total + 1; why_n[why] = why_n[why] + 1;
      if (why == OK) begin right[kind] = right[kind] + 1; style_r[asked_style] = style_r[asked_style] + 1; end
      else if (show > 0) begin
        show = show - 1; names(kind, why);
        $display("  wrong: #%0d at %0.1f us, %0s, sent %h/%b: %0s, heard %0d falls, value %h, began %0.3f us after",
                 total, $realtime / 1000.0, kname, d16, c7, wname, nf, got, nf > 0 ? (f[0] - fell) / 1000.0 : 0.0);
      end
      whole = !(kind == CUTQUIET || kind == CUTMARK || kind == NOMARK);
    end
  endtask

  // ---------------------------------------------------------------- the run
  integer sum;
  initial begin
    pull = 0; listening = 0; foul = 0; nf = 0; nr = 0; total = 0; wraps = 0; ongrid = 0; inbit = 0; answers = 0; split_answers = 0;
    seed = SEED; n = N; start_us = START_US; show = 10; me = ADDR; whole = 0;
    if ($value$plusargs("SEED=%d", seed)) ;
    if ($value$plusargs("N=%d", n)) ;
    if ($value$plusargs("START_US=%d", start_us)) ;
    if ($value$plusargs("SHOW=%d", show)) ;
    if ($value$plusargs("ADDR=%h", me)) ;
    for (i = 0; i < KINDS; i = i + 1) begin asked[i] = 0; right[i] = 0; end
    for (i = 0; i < WHYS; i = i + 1) why_n[i] = 0;
    for (i = 0; i < 4; i = i + 1) begin style_a[i] = 0; style_r[i] = 0; end
    for (i = 0; i < 8; i = i + 1) begin know_lo[i] = 0; know_hi[i] = 0; regs[i] = 0; first_seen[i] = 16'hxxxx; end
    when_min = 1e9; when_max = 0; rate_min = 1e9; rate_max = 0;
    low1_min = 1e9; low1_max = 0; low0_min = 1e9; low0_max = 0;
    hot = below(8);
    #(start_us * 1000.0);
    t = $realtime + 25000.0; at(t - 60.0);
    if (foul) $display("  note: the wire was pulled low before the first request");

    while (total < n - 8) begin
      k = below(100);
      if      (k < 20) request(READ);
      else if (k < 55) request(WRITE);
      else if (k < 65) request(BADCHK);
      else if (k < 70) request(ANSCHK);
      else if (k < 78) request(OTHER);
      else if (k < 86) request(NEIGHBOUR);
      else if (k < 91) request(CUTQUIET);
      else if (k < 96) request(CUTMARK);
      else             request(whole ? NOMARK : READ);       // with a whole message before it, see NOTES.md
    end
    // every register once more, so that a write that should not have happened cannot hide
    for (i = 0; i < 8; i = i + 1) begin forced = 1; forced_reg = i; request(READ); end

    // Not judged: a request cut in two by a pause. The page does not say when a sensor gives up on half a message.
    for (i = 0; i < 20; i = i + 1) begin
      new_sender; d16 = $random(seed); d16[15:11] = {me, 1'b0}; msg = {d16, check(REQ, d16)};
      cut = 1 + below(22);
      if (t < $realtime + 60.0) t = $realtime + 60.0;
      say(1, msg, 0, cut); t = tend + between(20700.0, 60000.0); say(0, msg, cut, 23 - cut);
      ear_open; wait_answer; listening = 0;
      if (nf > 0) split_answers = split_answers + 1;
      t = $realtime + 25000.0; at(t - 60.0);
    end

    for (i = 0; i < KINDS; i = i + 1) begin
      names(i, 0); $display("  %10s %5d right of %5d", kname, right[i], asked[i]);
    end
    $display("  my timing: exact %0d/%0d, 3%% off %0d/%0d, random %0d/%0d, corners %0d/%0d", style_r[0], style_a[0],
             style_r[1], style_a[1], style_r[2], style_a[2], style_r[3], style_a[3]);
    $display("  wrong because: spoke %0d, no answer %0d, edge count %0d, check %0d, value %0d, timing %0d, when %0d",
             why_n[SPOKE], why_n[NONE], why_n[SHAPE], why_n[CHECK], why_n[VALUE], why_n[TIMING], why_n[WHEN]);
    if (answers > 0) begin
      $display("  answers read: %0d, began %0.3f to %0.3f us after, rate %0.4f to %0.4f", answers,
               when_min/1000.0, when_max/1000.0, rate_min, rate_max);
      $display("  low in a 1: %0.3f to %0.3f us, low in a 0: %0.3f to %0.3f us", low1_min/1000.0, low1_max/1000.0,
               low0_min/1000.0, low0_max/1000.0);
      $display("  edges in place counted from each bit's own fall: %0d of %0d, from the start of the message: %0d of %0d",
               inbit, answers, ongrid, answers);
    end
    $display("  high bytes that went from 255 to 0: %0d%0s", wraps, wraps == 0 ? " (NOT TESTED, ask more)" : "");
    $write("  registers when first seen:");
    for (i = 0; i < 8; i = i + 1) $write(" %h", first_seen[i]);
    $display("");
    $display("  not judged: %0d of 20 requests cut in two by a pause were answered", split_answers);
    sum = 0;
    for (i = 0; i < KINDS; i = i + 1) sum = sum + right[i];
    $display("DONE %0d %0d", sum, total);
    if (FINISH) $finish;
  end

endmodule
