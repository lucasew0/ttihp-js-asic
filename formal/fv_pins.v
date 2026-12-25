// Fault injector, any settings, any time: electrical safety, transparency, and duration.
`default_nettype none
module fv_pins (input wire clk);
  (* anyseq *) wire rst, fire, clear; (* anyseq *) wire [5:0] act; (* anyseq *) wire [15:0] width;
  (* anyseq *) wire [1:0] pins, in_out, in_oe, in_od; (* anyseq *) wire [3:0] ud, us;
  wire [1:0] out, oe; wire [3:0] flip, bad; wire active, start, stop;
  braavos_lab_fault #(.NP(2)) dut (.clk(clk), .rst(rst), .fire(fire), .clear(clear), .act(act), .pins(pins),
      .width(width), .used_data(ud), .used_stuff(us), .in_out(in_out), .in_oe(in_oe), .in_od(in_od),
      .out(out), .oe(oe), .flip(flip), .bad_stuff(bad), .active(active), .start(start), .stop(stop));
  always @* begin
    // an open-drain pin is never driven high, whatever the engines, the settings and the past are
    assert ((oe & out & in_od) == 0);
    // pins that are not named, and all pins without a fault, are untouched (engines never raise an open-drain pin)
    if ((in_out & in_od) == 0) begin
      assert (((out ^ in_out) & ~pins) == 0 && ((oe ^ in_oe) & ~pins) == 0);
      if (!active) assert (out == in_out && oe == in_oe);
    end
    // "high" never makes the chip drive a push-pull pin that its engine is not driving
    if (active && act[2:0] == 3'd2) assert ((oe & ~in_oe & ~in_od) == 0);
    if (!active) assert (flip == 0 && bad == 0);
    assert ((flip & (flip - 4'd1)) == 0 && (flip == 0 || bad == 0));
  end
  reg past = 0; always @(posedge clk) past <= 1;
  always @(posedge clk) if (past) begin
    if ($past(clear) || $past(rst)) assert (!active);         // clear always ends it, at once
  end
endmodule
