// SPDX-License-Identifier: Apache-2.0
// One execute port supplies at most one event per clock. Count saturates.
// Window W accepts gaps of 1..W+1 clocks, measured at instruction commit.
module braavos_pair (
    input wire clk, rst, configure,
    input wire [15:0] config_word,
    input wire [1:0] event_valid,
    input wire [15:0] event_word,
    output reg enabled,
    output wire [15:0] status,
    output reg [15:0] count, first_word, second_word
);
  reg pending, first_tid;
  reg [1:0] fault; // 1 data mismatch, 2 second event from same thread, 3 deadline
  reg [7:0] window, age;
  assign status = {age, 3'b000, first_tid, pending, enabled, fault};
  always @(posedge clk) begin
    if (rst || configure) begin
      enabled <= !rst && config_word[0];
      window <= rst ? 0 : config_word[15:8];
      age <= 0;
      pending <= 0;
      first_tid <= 0;
      fault <= 0;
      count <= 0;
      first_word <= 0;
      second_word <= 0;
    end else if (enabled && fault == 0) begin
      if (|event_valid) begin
        if (!pending) begin
          pending <= 1;
          first_tid <= event_valid[1];
          first_word <= event_word;
          age <= 0;
        end else begin
          second_word <= event_word;
          pending <= 0;
          if (event_valid[1] == first_tid)
            fault <= 2;
          else if (event_word != first_word)
            fault <= 1;
          else if (!(&count))
            count <= count + 1'b1;
        end
      end else if (pending) begin
        if (age == window) begin
          fault <= 3;
          pending <= 0;
          second_word <= 0;
        end else
          age <= age + 1'b1;
      end
    end
  end
endmodule
