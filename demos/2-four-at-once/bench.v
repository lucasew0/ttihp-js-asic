// One chip, four engines, four protocols. The Loft bus has its peer from demo 1, the SPI pins have a device that answers.
`timescale 1ns / 1ps
module bench;
  reg clk = 0, rst_n = 0;
  always #8.333 clk = ~clk;                                             // 60 MHz

  wire [7:0] uo, out, oe;
  reg  [2:0] host = 3'b010;                                             // SCK, CS, MOSI
  wire pull, miso;
  wire loft = !(pull || oe[0] && !out[0]);                              // pulled up; low if either end pulls
  wire uart = uo[0], leds = uo[1], sck = uo[2], mosi = uo[3], cs = uo[4];
  tt_um_lucasew0_braavos chip (.ui_in({host, 4'd0, miso}), .uo_out(uo), .uio_in({7'h7F, loft}), .uio_out(out), .uio_oe(oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  loft_peer peer (.line(loft), .pull(pull));

  // An SPI device, mode 0: it says 0xA5 first and then each byte that it got, turned over bit by bit
  reg [7:0] in, answer = 8'hA5;
  reg [2:0] bits;
  always @(posedge sck or posedge cs) if (cs) bits <= 0; else begin in <= {in[6:0], mosi}; bits <= bits + 1; end
  always @(negedge sck or posedge cs) if (cs) answer <= 8'hA5; else answer <= bits == 0 ? ~in : answer << 1;
  assign #12 miso = answer[7];

  reg [8:0] boot [0:4095];
  integer length, i, b, n, k, kind, what, pause, us, w;
  reg [15:0] word;
  realtime start;
  reg [8*200:1] file;
  task byte_out(input [7:0] v);
    for (b = 7; b >= 0; b = b - 1) begin host[0] = v[b]; #100 word = {word[14:0], uo[7]}; host[2] = 1; #100 host[2] = 0; end
  endtask

  initial begin
    if (!$value$plusargs("boot=%s", file)) $finish;
    $readmemh(file, boot);
    if (!$value$plusargs("length=%d", length)) $finish;
    if (!$value$plusargs("us=%d", us)) us = 500;
    if ($value$plusargs("seed=%d", n)) peer.dice = 32'd2654435769 * n + 1;
    if (!$value$plusargs("address=%h", peer.home)) peer.home = 5;
    for (n = 0; n < 8; n = n + 1) peer.mirror[n] = 0;
    #200 rst_n = 1; #200;
    for (i = 0; i < length; i = i + 1) begin                            // the last transfer starts the engines, all on one clock
      host = 3'b000;
      if (i == length - 5) if ($value$plusargs("wave=%s", file)) begin $dumpfile(file); $dumpvars(0, bench.loft, uart, leds, sck, mosi, miso, cs); end
      byte_out(boot[i][7:0]);
      if (boot[i][8]) begin #100 host = 3'b010; #200; end
    end
    start = $realtime;
    #1000;
    if ($test$plusargs("loft")) while ($realtime < start + 1000.0 * us) begin
      peer.roll(-29, 29, k); peer.pace = 1.0 + k / 1000.0;
      peer.roll(0, 7, kind); peer.roll(0, 4095, what); peer.roll(1000, 9000, pause);
      if (kind > 4) kind = 0;
      peer.exchange(kind, what);
      if (peer.why != "") $display("WRONG %0s", peer.why);
      #(pause);
    end
    if ($realtime < start + 1000.0 * us) #(start + 1000.0 * us - $realtime);
    $dumpoff;
    $display("DONE %0d %0d %0d", peer.right, peer.asked, peer.answers);
    host = 3'b000; byte_out(8'h02); byte_out(8'h80); byte_out(8'h80); byte_out(8'h02); byte_out(8'hF0); #100 host = 3'b010; #300;   // everything stops
    host = 3'b000; byte_out(8'h03); byte_out(8'h01); byte_out(8'h40); byte_out(8'h00);                                              // what SPI has brought into memory
    for (w = 0; w < 64; w = w + 1) begin byte_out(0); byte_out(0); $display("GOT %h", word); end
    $finish;
  end
endmodule
