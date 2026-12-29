// The same chip and the same boot file as in bench.v, with the second judge at the other end of the wire (second-peer/judge.v).
// The judge decides when it is over.
`timescale 1ns / 1ps
module bench;
  reg clk = 0, rst_n = 0;
  always #8.333 clk = ~clk;                                             // 60 MHz

  wire [7:0] uo, out, oe;
  reg  [2:0] host = 3'b010;                                             // SCK, CS, MOSI
  wire pull;
  wire line = !(pull || oe[0] && !out[0]);                              // pulled up; low if either end pulls. uio0 is the chip's pin
  tt_um_lucasew0_braavos chip (.ui_in({host, 5'd0}), .uo_out(uo), .uio_in({7'h7F, line}), .uio_out(out), .uio_oe(oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  judge #(.START_US(600)) j (.line(line), .pull(pull));                 // the chip is loaded after 0.4 ms

  reg [8:0] boot [0:4095];
  integer length, i, b;
  reg [8*200:1] file;
  initial begin
    if (!$value$plusargs("boot=%s", file)) $finish;
    $readmemh(file, boot);
    if (!$value$plusargs("length=%d", length)) $finish;
    #200 rst_n = 1; #200;
    for (i = 0; i < length; i = i + 1) begin
      host = 3'b000;
      for (b = 7; b >= 0; b = b - 1) begin
        host[0] = boot[i][b]; #100 host[2] = 1; #100 host[2] = 0;
      end
      if (boot[i][8]) begin #100 host = 3'b010; #200; end
    end
  end
endmodule
