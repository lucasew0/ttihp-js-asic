// NOT TODAY between two I2C cores that somebody else wrote (Alex Forencich's verilog-i2c, see ../cores/fetch.sh):
// his controller is the computer, his target with 64 registers behind it is the device.
`default_nettype none
module nottoday_outside (
    input  wire       clk, rst_n,
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [6:0] c_addr,
    input  wire       c_start, c_read, c_write, c_stop, c_valid,
    output wire       c_ready,
    input  wire [7:0] w_data,
    input  wire       w_valid, w_last,
    output wire       w_ready,
    output wire [7:0] r_data,
    output wire       r_valid,
    output wire       missed, busy,
    input  wire       forget,       // the device resets in this clock
    input  wire       die,          // the device is dead until its power has been off
    input  wire       jam,          // the same, and it pulls the data line low
    input  wire [5:0] look,
    output wire [7:0] seen
);
  wire [7:0] uio_out, uio_oe;
  wire m_scl, m_sda, s_scl, s_sda;
  wire power = uo_out[0];
  reg  dead, jammed;
  reg  [9:0] off;
  wire hs, hc, ds, dc;
  line l0 (.clk(clk), .low((uio_oe[0] & ~uio_out[0]) | ~m_sda), .y(hs));
  line l1 (.clk(clk), .low((uio_oe[1] & ~uio_out[1]) | ~m_scl), .y(hc));
  line l2 (.clk(clk), .low((uio_oe[2] & ~uio_out[2]) | (~s_sda & alive) | (jammed & power)), .y(ds));
  line l3 (.clk(clk), .low((uio_oe[3] & ~uio_out[3]) | (~s_scl & alive)), .y(dc));
  tt_um_lucasew0_braavos chip (.ui_in(ui_in), .uo_out(uo_out), .uio_in({4'hF, dc, ds, hc, hs}), .uio_out(uio_out), .uio_oe(uio_oe),
                               .ena(1'b1), .clk(clk), .rst_n(rst_n));

  i2c_master computer (.clk(clk), .rst(~rst_n), .s_axis_cmd_address(c_addr), .s_axis_cmd_start(c_start), .s_axis_cmd_read(c_read),
      .s_axis_cmd_write(1'b0), .s_axis_cmd_write_multiple(c_write), .s_axis_cmd_stop(c_stop), .s_axis_cmd_valid(c_valid), .s_axis_cmd_ready(c_ready),
      .s_axis_data_tdata(w_data), .s_axis_data_tvalid(w_valid), .s_axis_data_tready(w_ready), .s_axis_data_tlast(w_last),
      .m_axis_data_tdata(r_data), .m_axis_data_tvalid(r_valid), .m_axis_data_tready(1'b1), .m_axis_data_tlast(),
      .scl_i(hc), .scl_o(m_scl), .scl_t(), .sda_i(hs), .sda_o(m_sda), .sda_t(), .busy(busy), .bus_control(), .bus_active(),
      .missed_ack(missed), .prescale(16'd38), .stop_on_idle(1'b0));

  // the device
  wire rst = ~rst_n | ~power | dead | forget;
  reg  up;                                  // awake after a reset
  reg  [11:0] boot;
  wire alive = up & ~rst;
  always @(posedge clk) begin
    if (!rst_n) begin dead <= 0; jammed <= 0; off <= 0; end
    else begin
      off <= (~power & ~ds & ~dc) ? off + {9'd0, ~&off} : 10'd0;     // fed through its bus lines it does not lose its power
      if (die | jam) dead <= 1;
      if (jam) jammed <= 1;
      if (&off) begin dead <= 0; jammed <= 0; end
    end
    boot <= rst ? 12'd0 : boot + {11'd0, ~&boot};
    up   <= ~rst & &boot;
  end
  wire [7:0] d;
  wire dv, dl, take;
  reg  [7:0] regs [0:63];
  reg  [5:0] ptr;
  reg  first;
  i2c_slave target (.clk(clk), .rst(~alive), .release_bus(1'b0), .s_axis_data_tdata(regs[ptr]), .s_axis_data_tvalid(1'b1), .s_axis_data_tready(take),
      .s_axis_data_tlast(1'b0), .m_axis_data_tdata(d), .m_axis_data_tvalid(dv), .m_axis_data_tready(1'b1), .m_axis_data_tlast(dl),
      .scl_i(dc), .scl_o(s_scl), .scl_t(), .sda_i(ds), .sda_o(s_sda), .sda_t(), .busy(), .bus_address(), .bus_addressed(), .bus_active(),
      .enable(1'b1), .device_address(7'h68), .device_address_mask(7'h7f));
  integer i;
  always @(posedge clk)
    if (~alive) begin
      ptr <= 0; first <= 1;
      for (i = 0; i < 64; i = i + 1) regs[i] <= 8'd37 * i[7:0] + 8'd11;
    end else begin
      if (take) ptr <= ptr + 6'd1;
      if (dv) begin
        first <= dl;
        if (first) ptr <= d[5:0]; else begin regs[ptr] <= d; ptr <= ptr + 6'd1; end
      end
    end
  assign seen = regs[look];
endmodule

module line (input wire clk, low, output wire y);      // falls at once, rises after 200 ns
  reg [3:0] n;
  always @(posedge clk) n <= low ? 4'd0 : n + {3'd0, n < 4'd12};
  assign y = ~low & (n == 4'd12);
endmodule
