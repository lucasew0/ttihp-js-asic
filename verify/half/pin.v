// Every sequence of 8 clocks of (next, late), each after a reset that a
// clock edge ends, with the pin turned over and not: 131,072 sequences. The cell has 4 bits of
// state, so this reaches every state it can be in and tries every input there. `errors` counts clocks in
// which the pin is not: the old level until the falling edge for a late change, else the new level at once.
`timescale 1ns / 1ps
module check;
  reg clk = 0, rst = 1, next = 1, late = 0, level = 1, inv = 0;
  reg shown;
  wire pin;
  integer s, k, i, moves = 0, errors = 0, seen = 0;
  braavos_halfedge dut (.clk(clk), .rst(rst), .next(next), .level(level), .late(late), .inv(inv), .pin(pin));
  always @(posedge clk) level <= rst ? 1'b1 : next;
  always @(pin) moves = moves + 1;
  task clock(input want_first);
    begin
      moves = 0;
      #1 clk = 1; #1 if (pin !== (want_first ^ inv) || moves > 1) errors = errors + 1;
      moves = 0;
      clk = 0; #1 if (pin !== (level ^ inv) || moves > 1) errors = errors + 1;
    end
  endtask
  initial begin
    for (i = 0; i < 2; i = i + 1) for (s = 0; s < 65536; s = s + 1) begin
      inv = i; rst = 1; next = 1; late = 0; clk = 0;
      repeat (2) begin #1 clk = 0; #1 clk = 1; end
      #1 rst = 0; #1 clk = 0; #1 if (pin !== ~inv) errors = errors + 1;
      for (k = 0; k < 8; k = k + 1) begin
        {next, late} = s >> (2 * k);
        shown = late ? level : next;
        if (late && next != level) seen = seen + 1;
        clock(`ifdef BROKEN next `else shown `endif);
      end
    end
    $display("errors %0d, late changes %0d", errors, seen);
    $finish;
  end
endmodule
