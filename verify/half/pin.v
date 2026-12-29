// Every sequence of 4 clocks of (level, low, high, second), from both states that show the pin's level: 131,072 sequences.
// `first` is what the level chooses. The cell has
// 2 bits of state, so this reaches every state it can be in and tries every input there. `errors` counts clocks in which the
// pin is not `first` after the rising edge and `second` after the falling edge, or moves more than once at an edge.
// The first clock after power-up may show anything after the rising edge: the flops start at random.
`timescale 1ns / 1ps
module check;
  reg clk = 0, level = 0, low = 0, high = 0, second = 0;
  wire first = level ? high : low;
  wire pin;
  integer s, k, i, moves = 0, errors = 0, seen = 0;
  braavos_halfedge dut (.clk(clk), .level(level), .low(low), .high(high), .second(second), .pin(pin));
  always @(pin) moves = moves + 1;
  initial begin
    for (i = 0; i < 2; i = i + 1) for (s = 0; s < 65536; s = s + 1) begin
      dut.up = i; dut.down = i;
      for (k = 0; k < 4; k = k + 1) begin
        {level, low, high, second} = s >> (4 * k);
        #1 if (first != second) seen = seen + 1;
        moves = 0;
        clk = 1; #1 if (pin !== `ifdef BROKEN second `else first `endif || moves > 1) errors = errors + 1;
        moves = 0;
        clk = 0; #1 if (pin !== second || moves > 1) errors = errors + 1;
      end
    end
    $display("errors %0d, late changes %0d", errors, seen);
    $finish;
  end
endmodule
