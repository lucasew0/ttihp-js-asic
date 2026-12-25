// Whatever two channels do for up to N clocks, playing the recording back shows the same levels, clock for clock.
`default_nettype none
module fv_roundtrip (input wire clk);
  localparam AW = 4, LW = 2, N = 9;           // d = 1..3, so gap words are needed after 3 quiet clocks
  (* anyseq *) wire [1:0] wire_in;
  (* anyconst *) wire [3:0] stop_at;
  reg  [5:0] t = 0;
  always @(posedge clk) if (~&t) t <= t + 1;
  wire rst = (t == 0);
  always @* assume (stop_at >= 3 && stop_at <= N + 2);
  reg [1:0] p = 0;
  always @(posedge clk) p <= wire_in;

  wire rec_stop = (t == stop_at);
  wire load     = (t == stop_at + 1);
  wire m_en, m_we; wire [AW-1:0] m_addr; wire [15:0] m_wdata; reg [15:0] m_rdata;
  wire [7:0] play_lev; wire play_drv, recording, triggered, wrapped, rec_done, play_done, play_on, play_run;
  wire [AW-1:0] wptr, trig_addr;
  braavos_lab_trace #(.AW(AW), .LW(LW)) dut (
      .clk(clk), .rst(rst), .probe({6'd0, p}), .rec_start(t == 1), .rec_stop(rec_stop), .trig(1'b0), .mark(1'b0),
      .post(4'd0), .play_load(load), .play_go(load), .play_stop(1'b0), .play_addr(4'd0), .play_len({1'b0, wptr}),
      .play_lev(play_lev), .play_drv(play_drv), .m_en(m_en), .m_we(m_we), .m_addr(m_addr), .m_wdata(m_wdata),
      .m_rdata(m_rdata), .recording(recording), .triggered(triggered), .wrapped(wrapped), .wptr(wptr),
      .trig_addr(trig_addr), .rec_done(rec_done), .play_done(play_done), .play_on(play_on), .play_run(play_run));

  // The memory as the chip has it: request registered, data one clock after that
  reg [15:0] mem [0:15];
  reg en1; reg we1; reg [AW-1:0] a1; reg [15:0] d1;
  always @(posedge clk) begin
    en1 <= m_en; we1 <= m_we; a1 <= m_addr; d1 <= m_wdata;
    if (en1 & we1) mem[a1] <= d1;
    if (en1 & ~we1) m_rdata <= mem[a1];
  end

  reg [2*(N+2)-1:0] seen = 0; reg [3:0] len = 0;       // what was on the wire while recording
  reg [3:0] k = 0; reg [7:0] q = 0;
  always @(posedge clk) begin
    if (t != 0 && recording) begin seen[2*len +: 2] <= p; len <= len + 1; end
    if (t != 0 && play_drv && k < len) begin
      k <= k + 1;
      assert (play_lev == {6'd0, seen[2*k +: 2]});
    end
    if (t != 0 && recording) assert (!wrapped);
    // it does play, to the end
    if (t == stop_at + 13 + N) assert (k == len);
    cover (k == N && k == len);
  end
endmodule
