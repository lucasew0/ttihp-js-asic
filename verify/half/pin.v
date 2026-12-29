// Every sequence of 4 clocks of (rise, fall, low, high), from both states that show the pin's level: 131,072 sequences.
// `first` is what `rise` chooses, `second` what `fall` chooses. The third flop, `later`, is new at every rising edge, so this
// reaches every state the cell can be in and tries every input there. `errors` counts clocks in which the pin is not `first`
// after the rising edge and `second` after the falling edge, or moves more than once at an edge. Between the edges all inputs
// change: only what they are at the rising edge may count.
// The first clock after power-up may show anything after the rising edge: the flops start at random.
`timescale 1ns / 1ps
module check;
  reg clk = 0, rise = 0, fall = 0, low = 0, high = 0, first, second;
  wire pin;
  integer s, k, i, moves = 0, errors = 0, seen = 0;
  braavos_halfedge dut (.clk(clk), .rise(rise), .fall(fall), .low(low), .high(high), .pin(pin));
  always @(pin) moves = moves + 1;
  initial begin
    for (i = 0; i < 2; i = i + 1) for (s = 0; s < 65536; s = s + 1) begin
      dut.up = i; dut.down = i; dut.later = ~i;
      for (k = 0; k < 4; k = k + 1) begin
        {rise, fall, low, high} = s >> (4 * k);
        first = rise ? high : low; second = fall ? high : low;
        #1 if (first != second) seen = seen + 1;
        moves = 0;
        clk = 1; #1 if (pin !== `ifdef BROKEN second `else first `endif || moves > 1) errors = errors + 1;
        {rise, fall, low, high} = ~{rise, fall, low, high};
        #1 moves = 0;
        clk = 0; #1 if (pin !== second || moves > 1) errors = errors + 1;
      end
    end
    $display("errors %0d, late changes %0d", errors, seen);
    $finish;
  end
endmodule
