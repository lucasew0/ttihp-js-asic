// "After A, N times B, D clocks later" for every choice of N, D and event pattern in the window.
`default_nettype none
module fv_seq (input wire clk);
  localparam T = 14;
  (* anyseq *) wire a, b; (* anyconst *) wire [15:0] n, d; (* anyconst *) wire restart_on;
  reg [4:0] t = 0; always @(posedge clk) if (t != 31) t <= t + 1;
  always @* begin assume (n <= 5 && d <= 5); end
  wire fire, armed;
  braavos_lab_seq dut (.clk(clk), .rst(t == 0), .ev({29'd0, b, a, 1'b1}), .arm(t == 1), .disarm(1'b0),
                       .cfg({restart_on, 1'b0, 5'd2, 5'd1}), .n(n), .d(d), .fire(fire), .armed(armed));
  // Written from the definition, not from the state machine: `last` is the latest clock that starts a count,
  // `cnt` the B events after it, `hit` the clock in which the condition became true.
  reg started = 0, met = 0, fired = 0; reg [4:0] cnt = 0, hit = 0;
  wire live   = (t >= 2);
  wire begins = live & a & ~met & (~started | restart_on);
  wire [4:0] cnt_now = begins ? 5'd0 : cnt + (started & b);
  wire met_now = live & ~met & (started | begins) & (cnt_now == n[4:0]);
  wire [4:0] hit_now = met_now ? t : hit;
  wire want = (met | met_now) & ~fired & (t == hit_now + d[4:0]);
  always @(posedge clk) begin
    if (begins) started <= 1;
    cnt <= cnt_now;
    if (met_now) begin met <= 1; hit <= t; end
    if (want) fired <= 1;
    if (t != 0) assert (fire == want);
    cover (fire && n == 3 && d == 2);
  end
endmodule
