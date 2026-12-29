// The other end of the Loft bus (demos/1-spec-to-wire/SPEC.md) in hardware: it asks the chip without a pause, measures every edge of the answers
// and counts. Written from the page, for a 50 MHz clock, so 1 us is 50 clocks. The numbers in brackets are the rules of the page.
`default_nettype none
module loft_judge #(parameter [3:0] ADDRESS = 4'd5) (
    input  wire clk, input wire go,             // go: the chip has its program
    input  wire line, output reg pull,          // the wire, and whether this end pulls it low
    output reg  right, output reg wrong         // one clock for each exchange
);
  // Chance: a shift register with 64 bits that steps on every clock and begins again after some 10,000 years
  reg [63:0] dice = 64'h9E3779B97F4A7C15;
  always @(posedge clk) dice <= {dice[62:0], dice[63] ^ dice[62] ^ dice[60] ^ dice[59]};

  reg [15:0] mirror [0:7];                      // what the chip's registers have to hold (6)
  function [6:0] remainder(input [15:0] bits, input [6:0] first);       // (4)
    integer i;
    begin
      remainder = first;
      for (i = 15; i >= 0; i = i - 1)
        remainder = {remainder[5:0], 1'b0} ^ ((remainder[6] ^ bits[i]) ? 7'h09 : 7'h00);
    end
  endfunction

  // This end's own clock error for one exchange, up to 2.9 % (9)
  reg  signed [5:0] pace;
  function [8:0] paced(input [8:0] n, input signed [5:0] k);
    reg signed [15:0] more;
    begin more = $signed({1'b0, n}) * k; paced = n + {{3{more[15]}}, more[15:10]}; end
  endfunction

  // ------------------------------------------------------------------ the wire as this end sees it
  reg s1 = 1'b1, s2 = 1'b1, s3 = 1'b1;
  always @(posedge clk) begin s1 <= line; s2 <= s1; s3 <= s2; end
  wire fell = s3 & ~s2, rose = ~s3 & s2;
  reg [10:0] since;                             // clocks since it fell
  always @(posedge clk) if (fell) since <= 11'd1; else if (!(&since)) since <= since + 11'd1;

  // ------------------------------------------------------------------ one exchange after the other
  localparam WAIT = 3'd0, DRAW = 3'd1, MARK = 3'd2, SEND = 3'd3, QUIET = 3'd4, HEAD = 3'd5, HEAR = 3'd6, SAY = 3'd7;
  reg [2:0]  state = WAIT;
  reg [9:0]  left;                              // clocks until the next step of sending, or of a pause
  reg [22:0] frame;
  reg [4:0]  count, cut;                        // bits done; bits of a message that breaks off
  reg        broken, answer;                    // this message breaks off; an answer is due
  reg        again;                             // and after it comes the whole one, from the beginning (3)
  reg [15:0] ask;
  reg [22:0] whole, got;
  reg        bad;

  wire [2:0] kind = dice[2:0];                  // 0-3 good, 4 broken off and begun again, 5 damaged, 6 for somebody else, 7 cut short
  wire [15:0] drawn = {kind == 3'd6 ? ADDRESS ^ {dice[6:4] == 3'd0 ? 3'd1 : dice[6:4], dice[3]} : ADDRESS, dice[18:7]};
  wire [4:0] place = dice[23:19] > 5'd22 ? dice[23:19] - 5'd16 : dice[23:19];
  wire signed [5:0] drift = $signed(dice[29:24]) > 6'sd29 ? 6'sd29 : $signed(dice[29:24]) < -6'sd29 ? -6'sd29 : $signed(dice[29:24]);
  wire signed [3:0] shake = $signed(dice[31:28]) == -4'sd8 ? 4'sd0 : $signed(dice[31:28]) > 4'sd4 ? 4'sd4 : $signed(dice[31:28]) < -4'sd4 ? -4'sd4 : $signed(dice[31:28]);

  wire bit_now = frame[22];
  reg  [8:0] slot, one, zero, zero_2;           // the lengths of (2) with this end's clock error
  always @(posedge clk) begin slot <= paced(9'd100, pace); one <= paced(9'd25, pace); zero <= paced(9'd62, pace); zero_2 <= paced(9'd63, pace); end
  wire [8:0] low = (bit_now ? one : dice[7] ? zero : zero_2) + {{5{shake[3]}}, shake};      // its edge up to 80 ns off
  reg  [8:0] high;
  // Is this length within 3 % and 0.1 us (9)? One clock more for the two clocks of this circuit
  function near(input [10:0] t, input [10:0] least, input [10:0] most); near = t >= least && t <= most; endfunction

  integer i;
  always @(posedge clk) begin
    right <= 1'b0; wrong <= 1'b0;
    if (left != 0) left <= left - 10'd1;
    if (!go) begin
      state <= WAIT; left <= 10'd1000; pull <= 1'b0;
      for (i = 0; i < 8; i = i + 1) mirror[i] <= 16'd0;
    end else case (state)
      WAIT: if (left == 0) state <= DRAW;
      DRAW: begin
        ask    <= drawn;
        whole  <= {drawn, remainder(drawn, 7'h7F)};
        frame  <= {drawn, remainder(drawn, 7'h7F)} ^ (kind == 3'd5 ? 23'd1 << place : 23'd0);
        broken <= kind == 3'd4 || kind == 3'd7; again <= kind == 3'd4; answer <= kind <= 3'd4;
        cut    <= place; pace <= drift; bad <= 1'b0;
        pull   <= 1'b1; left <= 10'd124; count <= 5'd0; state <= MARK;
      end
      MARK: if (left == 0) begin                // low for 2.5 us, high for 1 us (3)
        if (pull) begin pull <= 1'b0; left <= 10'd49; end
        else if (broken && cut == 0) state <= SAY;                              // nothing but a mark
        else begin pull <= 1'b1; left <= low - 9'd1; high <= slot - low; state <= SEND; end
      end
      SEND: if (left == 0) begin
        if (pull) begin pull <= 1'b0; left <= high - 9'd1; count <= count + 5'd1; frame <= frame << 1; end
        else if (count == (broken ? cut : 5'd23)) state <= broken && again ? SAY : QUIET;
        else begin pull <= 1'b1; left <= low - 9'd1; high <= slot - low; end
      end
      QUIET: begin                              // the answer begins 8 to 12 us after the last bit fell (7), or never (8)
        count <= 5'd0;
        if (fell) begin state <= HEAD; bad <= !answer || !near(since, 11'd399, 11'd601); end
        else if (since > 11'd1000) begin state <= SAY; bad <= answer; end
      end
      HEAD: begin                               // its mark
        if (rose && !near(since, 11'd115, 11'd135)) bad <= 1'b1;
        if (fell) begin state <= HEAR; if (!near(since, 11'd163, 11'd187)) bad <= 1'b1; end
        else if (since > 11'd1000) begin state <= SAY; bad <= 1'b1; end
      end
      HEAR: begin                               // its bits: low for 0.5 us or 1.25 us, one every 2 us (2)
        if (rose) begin
          got <= {got[21:0], since < 11'd44}; count <= count + 5'd1;
          if (!near(since, 11'd18, 11'd32) && !near(since, 11'd54, 11'd71)) bad <= 1'b1;
        end
        if (fell && (count == 5'd23 || !near(since, 11'd90, 11'd110))) bad <= 1'b1;
        if (!fell && since > 11'd130) begin
          state <= SAY;
          if (count != 5'd23 || got != {mirror[ask[10:8]], remainder(mirror[ask[10:8]], 7'h2A)}) bad <= 1'b1;
        end
      end
      default: begin                            // the verdict. A message that broke off is followed at once by the whole one
        if (again) begin again <= 1'b0; broken <= 1'b0; frame <= whole; pull <= 1'b1; left <= 10'd124; count <= 5'd0; state <= MARK; end
        else if (broken && cut == 0) begin broken <= 1'b0; state <= QUIET; end
        else begin right <= !bad; wrong <= bad; left <= {3'd0, dice[6:0]}; state <= WAIT; end
      end
    endcase
    if (go && state == DRAW && drawn[15:12] == ADDRESS && drawn[11] && kind <= 3'd4)
      mirror[drawn[10:8]] <= {mirror[drawn[10:8]][15:8] + 8'd1, drawn[7:0]};
  end
endmodule
