// SPDX-License-Identifier: Apache-2.0
// A sensor for the Loft bus, made from SPEC.md to test judge.v. It is a model, not a chip.
// +BUG=0 is right; 1..45 each plant one mistake; 100.. are other right sensors, which the judge must accept.
`timescale 1ns/1ps
module device #(parameter [3:0] ADDR = 4'h5) (input wire line, output reg pull);
  integer bug, i, seed, served, heard;
  reg [15:0] regs [0:7];
  real rate, delay, t, fell, one, zero, mlow, mhigh, bitlen, cut10, cutm, tick;
  reg busy, inmsg; reg [23:0] sh; integer n;
  reg [15:0] a; reg [22:0] m;

  function [6:0] rem(input [6:0] start, input [15:0] d, input [6:0] poly);
    // long division of d * x^7, with the start value added to its first seven bits
    reg [22:0] v; integer k;
    begin
      v = {d, 7'b0} ^ {start, 16'b0};
      for (k = 22; k >= 7; k = k - 1) if (v[k]) v = v ^ ({15'b0, 1'b1, poly} << (k - 7));
      rem = v[6:0];
    end
  endfunction
  localparam [6:0] P = 7'b0001001;

  function real snap(input real x);                          // edges on a clock, for BUG=105
    snap = (tick == 0.0) ? x : $ceil(x / tick) * tick;
  endfunction
  task at(input real w); if (snap(w) > $realtime) #(snap(w) - $realtime); endtask
  function real jit(input integer x);                        // BUG=103: as far as rule 9 lets an edge go
    jit = (bug == 103) ? (($unsigned($random(seed)) % 2) ? 99.0 : -99.0) : 0.0;
  endfunction
  task sym(input real lo, input real len);
    begin at(t); pull = 1; at(t + lo * rate + jit(0)); pull = 0; t = t + len * rate; end
  endtask
  function [22:0] rev(input [22:0] x, input integer lo, input integer hi);
    integer k; begin rev = x; for (k = lo; k <= hi; k = k + 1) rev[k] = x[hi + lo - k]; end
  endfunction

  task answer(input [15:0] v);
    integer k, cnt, times;
    begin
      m = {v, rem(bug == 4 ? 7'h7f : 7'h2a, v, bug == 1 ? 7'b0010001 : P)};
      if (bug == 21) m = rev(m, 7, 22);
      if (bug == 22) m = rev(m, 0, 6);
      if (bug == 36 && served % 50 == 49) m[served % 23] = !m[served % 23];
      cnt = (bug == 28) ? 24 : (bug == 29) ? 22 : 23;
      t = fell + delay;
      if (bug == 41 && served % 60 == 59) t = fell + 12300.0;
      if (bug == 45) t = fell + 1700.0;
      for (times = 0; times < (bug == 40 ? 2 : 1); times = times + 1) begin
        sym(mlow, mlow + mhigh);
        for (k = 0; k < cnt; k = k + 1) sym(k < 23 && !m[22-k] ? zero : one, bitlen);
        t = t + 3000.0;
      end
      served = served + 1;
    end
  endtask

  task finish_request;
    reg good, mine, wr; reg [2:0] rg; reg [7:0] hi;
    begin
      a = sh[22:7]; wr = a[11]; rg = a[10:8];
      if (bug == 31) rg[2] = 0;
      if (bug == 44) wr = !wr;
      good = (sh[6:0] == rem(bug == 3 ? 7'h00 : 7'h7f, a, P));
      if (bug == 2) good = 1;
      if (bug == 5 && sh[6:0] == rem(7'h2a, a, P)) good = 1;
      mine = (a[15:12] == ADDR) || bug == 6 || (bug == 7 && a[14:12] == ADDR[2:0]);
      hi = regs[rg][15:8];
      if ((good && mine) || (bug == 24 && mine) || (bug == 27 && good)) begin
        i = regs[rg];
        if (wr || bug == 10) hi = (bug == 9 && hi == 255) ? 8'd255 : (bug == 12 && hi == 255) ? 8'd1 : (bug == 8) ? hi : hi + 8'd1;
        regs[rg] = {hi, wr || bug == 38 ? a[7:0] : regs[rg][7:0]};
        if (good && mine) begin
          busy = 1;
          answer(bug == 11 && wr ? i[15:0] : regs[rg]);
          busy = 0;
          if (bug == 35 && served == 100) begin #3000 pull = 1; #1000000000; end
        end
      end else if (bug == 30 && heard % 20 == 0) begin #9000 pull = 1; #200 pull = 0; end
    end
  endtask

  real down;
  initial begin
    bug = 0; seed = 7; if ($value$plusargs("BUG=%d", bug)) ;
    pull = 0; busy = 0; inmsg = 0; n = 0; sh = 0; served = 0; heard = 0; tick = 0.0; down = 0.0;
    rate = 1.0; delay = 10000.0; one = 500.0; zero = 1250.0; mlow = 2500.0; mhigh = 1000.0; bitlen = 2000.0;
    cut10 = 870.0; cutm = 1850.0;
    for (i = 0; i < 8; i = i + 1) regs[i] = (bug == 104) ? $random(seed) : 16'h0000;
    case (bug)
      13: delay = 7900.0;   14: delay = 12100.0;  15: one = 650.0;     16: zero = 1080.0;
      17: mlow = 2200.0;    18: bitlen = 2200.0;  19: rate = 0.96;     20: rate = 1.04;
      32: cut10 = 1150.0;   33: cutm = 1300.0;    34: cutm = 2400.0;   37: mhigh = 700.0;
      39: cut10 = 550.0;    43: one = 350.0;
      101: begin rate = 0.97; delay = 8010.0; end
      102: begin rate = 1.03; delay = 11990.0; end
      105: begin tick = 16.667; delay = 9990.0; end
    endcase
    if (bug != 42) forever begin
      wait (line === 1'b0); down = $realtime;
      wait (line === 1'b1);
      if (inmsg && bug != 106 && bug != 26 && down - fell > 5000.0) inmsg = 0;  // gave up on half a message
      fell = down;
      if ($realtime - down > cutm && !(bug == 25 && inmsg && n > 0)) begin inmsg = 1; n = 0; end
      else if (inmsg) begin
        sh = {sh[22:0], ($realtime - down) < cut10}; n = n + 1;
        if (bug == 23 && n == 16) begin                      // writes before it has seen the check
          if (sh[15:11] == {ADDR, 1'b1}) regs[sh[10:8]] = {regs[sh[10:8]][15:8] + 8'd1, sh[7:0]};
        end
        if (n == 23) begin
          heard = heard + 1; if (bug != 26) inmsg = 0; n = 0;
          if (bug == 23 && sh[22:18] == {ADDR, 1'b1}) regs[sh[17:15]][15:8] = regs[sh[17:15]][15:8] - 8'd1;
          finish_request;
        end
      end
    end
  end
endmodule
