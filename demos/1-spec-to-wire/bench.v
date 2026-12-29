// The chip, the peer, one wire with a pull-up, and a host that loads the chip and then never touches it again.
`timescale 1ns / 1ps
module bench;
  reg clk = 0, rst_n = 0;
  always #8.333 clk = ~clk;                                             // 60 MHz

  wire [7:0] uo, out, oe;
  reg  [2:0] host = 3'b010;                                             // SCK, CS, MOSI
  wire pull;
  wire line = !(pull || oe[0] && !out[0]);                         // pulled up; low if either end pulls. uio0 is the chip's pin
  tt_um_lucasew0_braavos chip (.ui_in({host, 5'd0}), .uo_out(uo), .uio_in({7'h7F, line}), .uio_out(out), .uio_oe(oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  loft_peer peer (.line(line), .pull(pull));

  // ------------------------------------------------------------------ boot.hex: bytes for the chip's SPI port, bit 8 ends a transfer
  reg [8:0] boot [0:4095];
  integer length, i, b;
  task load;
    for (i = 0; i < length; i = i + 1) begin
      host = 3'b000;
      for (b = 7; b >= 0; b = b - 1) begin
        host[0] = boot[i][b]; #100 host[2] = 1; #100 host[2] = 0;
      end
      if (boot[i][8]) begin #100 host = 3'b010; #200; end
    end
  endtask

  integer count, n, k, kind, what, pause, verbose, fights = 0, t0;
  reg [8*200:1] file;
  reg [8*10:1] name;
  always @(posedge clk) if (rst_n && oe[0] === 1 && out[0] !== 0) fights = fights + 1;     // rule 1: nobody drives the wire high

  initial begin
    if (!$value$plusargs("boot=%s", file)) $finish;
    $readmemh(file, boot);
    if (!$value$plusargs("length=%d", length)) $finish;
    if (!$value$plusargs("count=%d", count)) count = 40;
    if ($value$plusargs("seed=%d", n)) peer.dice = 32'd2654435769 * n + 1;
    if (!$value$plusargs("address=%h", peer.home)) peer.home = 5;
    verbose = $test$plusargs("verbose");
    if ($value$plusargs("wave=%s", file)) begin $dumpfile(file); $dumpvars(0, bench.line, peer.pull, bench.oe); end
    for (n = 0; n < 8; n = n + 1) peer.mirror[n] = 0;
    #200 rst_n = 1; #200 load;
    #5000;
    for (n = 0; n < count; n = n + 1) begin
      peer.roll(-29, 29, k); peer.pace = 1.0 + k / 1000.0;
      peer.roll(0, 7, kind); peer.roll(0, 4095, what); peer.roll(1000, 9000, pause);
      if (n < 2 || kind > 4) kind = 0;                                  // more than half of them are good requests
      if (n == 0) what = 12'hB42;                                       // write 42 into register 3
      if (n == 1) what = 12'h300;                                       // read it back
      case (kind) 0: name = "request"; 1: name = "damaged"; 2: name = "stranger"; 3: name = "cut short"; default: name = "restarted"; endcase
      t0 = $rtoi($realtime);
      peer.exchange(kind, what);
      if (verbose) $display("%8.1f us  %s  sent %h  back %s  %0s", t0 / 1000.0, name, peer.ask,
                            peer.heard ? "answer" : "silence", peer.why == "" ? "ok" : peer.why);
      if (peer.why != "" ) $display("WRONG %0s", peer.why);
      #(pause);
      if (peer.line !== 1) #40000;
    end
    if (fights) $display("WRONG the chip drove the wire high");
    $display("DONE %0d %0d %0d %0d", peer.right, peer.asked, peer.answers, $rtoi($realtime / 1000));
    $finish;
  end
endmodule
