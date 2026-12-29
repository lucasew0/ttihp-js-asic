// The controller of the Loft bus, and the judge of the sensor. Written from SPEC.md alone: no part of it comes from the chip,
// its programs or their tools. It measures in nanoseconds and has no clock in common with the chip.
`timescale 1ns / 1ps
module loft_peer (input wire line, output reg pull);     // pull: this end pulls the wire low
  initial pull = 0;

  reg [31:0] dice = 1;                      // xorshift, so that every simulator throws the same
  real    pace = 1.0;                       // this controller's own clock error, up to 3 % (rule 9)
  reg [3:0]  home;                          // address of the sensor that should be there
  reg [15:0] mirror [0:7];                  // what the sensor's registers have to hold by now
  integer asked = 0, right = 0, answers = 0;
  reg [8*40:1] why;

  task roll(input integer lo, input integer hi, output integer out);
    begin
      dice = dice ^ dice << 13; dice = dice ^ dice >> 17; dice = dice ^ dice << 5;
      out = lo + dice % (hi - lo + 1);
    end
  endtask

  // Rule 4 as a long division on paper: append seven zeros, subtract the divisor wherever a 1 leads
  function [6:0] remainder(input [15:0] bits, input [6:0] start);
    reg [22:0] rest;
    integer i;
    begin
      rest = {bits, 7'd0} ^ {start, 16'd0};
      for (i = 22; i >= 7; i = i - 1) if (rest[i]) rest = rest ^ (23'b10001001 << (i - 7));
      remainder = rest[6:0];
    end
  endfunction

  // ------------------------------------------------------------------ sending: low for `low`, high for `high`, edges up to 90 ns off
  realtime place;
  task piece(input real low, input real high);
    realtime rise, next;
    integer shaky;
    begin
      pull = 1;
      roll(-90, 90, shaky);
      rise = place + low * pace + shaky;
      next = place + (low + high) * pace;
      #(rise - $realtime) pull = 0;
      place = next;
      #(next - $realtime);
    end
  endtask

  realtime last_fall;
  task request(input [22:0] bits, input integer count);
    integer i;
    begin
      place = $realtime; last_fall = place;
      piece(2500, 1000);
      for (i = 22; i > 22 - count; i = i - 1) begin
        last_fall = $realtime;
        if (bits[i]) piece(500, 1500); else piece(1250, 750);
      end
    end
  endtask

  // ------------------------------------------------------------------ listening: every edge of the answer is measured
  realtime fell, rose, was;
  reg late;
  task edge_or(input real limit, input want);   // the next edge to `want`, or `late` after `limit` ns
    begin
      late = 0;
      fork
        if (want) @(posedge line); else @(negedge line);
        #(limit) late = 1;
      join_any
      disable fork;
    end
  endtask

  task verdict(input [8*40:1] text); if (why == "") why = text; endtask

  function apart(input real t, input real want); apart = t < want * 0.97 - 100 || t > want * 1.03 + 100; endfunction

  task hear(output [22:0] bits, output integer count);
    begin : listening
      bits = 0; count = 0;
      if (line !== 1) begin verdict("the wire is held low"); disable listening; end
      edge_or(20000 - ($realtime - last_fall), 0);
      if (late) disable listening;                                      // silence
      fell = $realtime;
      if (fell - last_fall < 8000) verdict("the answer begins too early");
      if (fell - last_fall > 12000) verdict("the answer begins too late");
      edge_or(4000, 1);
      if (late || apart($realtime - fell, 2500)) verdict("this is not a mark");
      was = fell + 1500;                                                // so that the first bit falls 2 us after it
      count = 0;
      edge_or(1500, 0);
      while (!late && count < 24) begin
        fell = $realtime;
        if (apart(fell - was, 2000)) verdict("a bit begins at the wrong time");
        was = fell;
        edge_or(1700, 1);
        rose = $realtime;
        if (late) verdict("low for too long");
        else if (!apart(rose - fell, 500)) bits = {bits[21:0], 1'b1};
        else if (!apart(rose - fell, 1250)) bits = {bits[21:0], 1'b0};
        else verdict("neither a 0 nor a 1");
        count = count + 1;
        edge_or(2500, 0);
      end
      if (count != 23) verdict("the answer has the wrong length");
    end
  endtask

  // ------------------------------------------------------------------ one exchange, and what is wrong with it
  localparam GOOD = 0, DAMAGED = 1, STRANGER = 2, CUT = 3, BROKEN_OFF = 4;
  reg [22:0] got;
  integer    heard;
  reg [15:0] ask;
  task exchange(input integer kind, input [11:0] what);

    reg [22:0] all, wrong;
    integer a, b, two, sent;
    begin
      why = "";
      ask = {home, what};
      roll(1, 15, a);
      if (kind == STRANGER) ask[15:12] = home + a;
      all = {ask, remainder(ask, 7'b1111111)};
      wrong = 0;
      if (kind == DAMAGED) begin
        roll(0, 22, a); roll(0, 22, b); roll(0, 1, two);                // one flipped bit, or two
        wrong[a] = 1;
        if (two) wrong[b] = 1;
      end
      roll(0, 22, sent);
      if (kind == BROKEN_OFF) request(all, sent);                       // rule 3: a mark in the middle begins a new message
      request(all ^ wrong, kind == CUT ? sent : 23);
      if ((kind == GOOD || kind == BROKEN_OFF) && ask[11]) mirror[ask[10:8]] = {mirror[ask[10:8]][15:8] + 8'd1, ask[7:0]};
      hear(got, heard);
      if (kind == GOOD || kind == BROKEN_OFF) begin
        if (heard == 0) verdict("no answer");
        else answers = answers + 1;
        if (got[6:0] !== remainder(got[22:7], 7'b0101010)) verdict("the check bits are wrong");
        if (got[22:7] !== mirror[ask[10:8]]) verdict("this is not what the register holds");
      end else if (heard != 0) verdict("answered where it has to be silent");
      asked = asked + 1;
      if (why == "") right = right + 1;
    end
  endtask
endmodule
