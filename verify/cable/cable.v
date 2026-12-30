// Two chips and four wires between them. Each end has its four pins on some net, or on none; every net has its own speed, and may be
// stuck, disturbed or cut while the simulation runs. A net is a number between 0 and 4095 that creeps towards what is driven.
module cable_top (
    input  wire        clk, input wire hold_b, input wire rst_n,
    input  wire [1:0]  off,                 // a chip without power: 1 the first one, 2 the other
    input  wire [7:0]  ui_a, ui_b, output wire [7:0] uo_a, uo_b,
    input  wire [11:0] net_a, net_b,        // three bits a pin: the net 0 to 3, 4 and more: open
    input  wire [31:0] rate,                // eight bits a net: part of the way to go in a clock, of 256
    input  wire [7:0]  stuck,               // two bits a net: 1 ground, 2 supply
    input  wire [15:0] noise,               // four bits a net: chance of a spike, 0 none, else 2^-(16 - n) a clock
    input  wire [4:0]  spike,               // its length in clocks
    output wire [3:0]  drive_a, drive_b, output wire [3:0] level,
    output reg  [31:0] fights               // clocks in which two outputs pull against each other
);
  wire [7:0] out_a, out_b, oe_a, oe_b;
  reg  gate_b;
  always @(negedge clk) gate_b <= !hold_b;
  wire clk_b = clk & gate_b;
  wire [3:0] in_a, in_b;
  tt_um_lucasew0_braavos a (.ui_in(ui_a), .uo_out(uo_a), .uio_in({4'hF, in_a}), .uio_out(out_a), .uio_oe(oe_a), .ena(1'b1), .clk(clk), .rst_n(rst_n & !off[0]));
  tt_um_lucasew0_braavos b (.ui_in(ui_b), .uo_out(uo_b), .uio_in({4'hF, in_b}), .uio_out(out_b), .uio_oe(oe_b), .ena(1'b1), .clk(clk_b), .rst_n(rst_n & !off[1]));
  assign drive_a = oe_a[3:0]; assign drive_b = oe_b[3:0];

  reg [3:0]  high, low;
  integer i;
  always @* begin
    high = 0; low = 0;
    for (i = 0; i < 4; i = i + 1) begin
      if (oe_a[i] && !net_a[3*i+2]) begin if (out_a[i]) high[net_a[3*i+:2]] = 1; else low[net_a[3*i+:2]] = 1; end
      if (oe_b[i] && !net_b[3*i+2]) begin if (out_b[i]) high[net_b[3*i+:2]] = 1; else low[net_b[3*i+:2]] = 1; end
    end
    for (i = 0; i < 4; i = i + 1) begin
      if (stuck[2*i]) low[i] = 1;
      if (stuck[2*i+1]) high[i] = 1;
    end
  end

  reg [31:0] dice;
  reg [4:0]  left [0:3];
  reg [3:0]  seen;
  reg [15:0] v [0:3];
  wire [15:0] goal [0:3];
  genvar g;
  generate for (g = 0; g < 4; g = g + 1) begin : gn
    wire alone = !high[g] && !low[g];                      // only the pull-ups: a hundredth of the drive
    assign goal[g] = stuck[2*g+1] ? 16'hFFFF : low[g] ? 16'd0 : 16'hFFFF;   // ground and supply are stronger than a pin
    wire signed [17:0] way  = $signed({2'b0, goal[g]}) - $signed({2'b0, v[g]});
    wire signed [27:0] step = way * $signed({2'b0, rate[8*g+:8]});
    always @(posedge clk) if (!rst_n) begin v[g] <= 16'hFFFF; seen[g] <= 1; left[g] <= 0; end else begin
      v[g] <= v[g] + (alone ? step[27:15] : step[23:8]) ;
      if (v[g] > 16'h9800) seen[g] <= 1; else if (v[g] < 16'h6800) seen[g] <= 0;
      if (left[g] != 0) left[g] <= left[g] - 1;
      else if (noise[4*g+:4] != 0 && ((dice >> (4 * g)) & (32'hFFFF >> noise[4*g+:4])) == 0) left[g] <= spike;
    end
    assign level[g] = seen[g] ^ (left[g] != 0);
    assign in_a[g] = net_a[3*g+2] ? 1'b1 : level[net_a[3*g+:2]];
    assign in_b[g] = net_b[3*g+2] ? 1'b1 : level[net_b[3*g+:2]];
  end endgenerate
  always @(posedge clk) if (!rst_n) begin dice <= 32'h1; fights <= 0; end else begin
    dice <= {dice[30:0], dice[31] ^ dice[21] ^ dice[1] ^ dice[0]};
    if ((high & low) != 0) fights <= fights + 1;
  end
endmodule
