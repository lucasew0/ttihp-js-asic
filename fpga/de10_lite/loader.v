// Stands in for the RP2350 that will sit beside the chip: loads boot.hex into the chip over its host SPI
// port, then keeps reading the mailbox. The first word is the sensor's ID, then X and Y take turns.
// `second`: load the other program, from word SECOND of the file on, and then leave the chip alone.
`default_nettype none
module loader #(parameter LENGTH = 1, parameter SECOND = 1, parameter HALF = 6) (
    input wire clk, input wire rst_n, input wire second, output reg booted,
    output reg sck, output reg cs_n, output reg mosi, input wire miso,
    output reg [15:0] id, output reg [15:0] x, output reg [15:0] y, output reg fresh
);
  // One entry per byte: bit 8 set on the last byte of a transfer
  (* romstyle = "logic" *) reg [8:0] boot [0:LENGTH-1];
  initial $readmemh("boot.hex", boot);

  reg [10:0] at;
  reg        polling_word;
  reg [2:0]  idx;                               // byte within a poll
  reg [1:0]  turn;                              // which word comes next: ID, X, Y
  reg [3:0]  wait_cnt;
  reg [3:0]  bit_cnt;
  reg [7:0]  out;
  reg [15:0] in;
  reg [2:0]  state;
  localparam LOAD = 3'd0, LOW = 3'd1, HIGH = 3'd2, STOP = 3'd3, GAP = 3'd4;

  // Reads: 03, address, dummy, two bytes of data. 0x80B1 is the mailbox status, 0x80B0 the mailbox.
  reg [7:0] poll;
  always @* case (idx)
    3'd0: poll = 8'h03;
    3'd1: poll = 8'h80;
    3'd2: poll = polling_word ? 8'hB0 : 8'hB1;
    default: poll = 8'h00;
  endcase
  wire last = booted ? (idx == 3'd5) : boot[at][8];

  always @(posedge clk) begin
    fresh <= 1'b0;
    if (!rst_n) begin
      sck <= 1'b0; cs_n <= 1'b1; mosi <= 1'b0; at <= second ? SECOND : 11'd0; booted <= 1'b0; polling_word <= 1'b0; idx <= 3'd0;
      turn <= 2'd0; wait_cnt <= 4'd0; bit_cnt <= 4'd0; state <= GAP; id <= 16'd0; x <= 16'd0; y <= 16'd0;
      out <= 8'd0; in <= 16'd0;
    end else if (wait_cnt != 4'd0) wait_cnt <= wait_cnt - 4'd1;
    else begin
      wait_cnt <= HALF - 1;
      case (state)
        LOAD: begin                             // chip selected, next byte
          cs_n <= 1'b0; out <= booted ? poll : boot[at][7:0]; bit_cnt <= 4'd7; state <= LOW;
        end
        LOW: begin mosi <= out[7]; out <= {out[6:0], 1'b0}; state <= HIGH; end
        HIGH: begin
          if (!sck) begin sck <= 1'b1; in <= {in[14:0], miso}; end
          else begin
            sck <= 1'b0;
            bit_cnt <= bit_cnt - 4'd1;
            if (bit_cnt != 4'd0) state <= LOW;
            else if (last) state <= STOP;
            else begin
              state <= LOAD;
              if (booted) idx <= idx + 3'd1; else at <= at + 11'd1;
            end
          end
        end
        STOP: begin
          cs_n <= 1'b1; state <= GAP; idx <= 3'd0;
          if (!booted) begin
            if (at == (second ? LENGTH : SECOND) - 1) booted <= 1'b1; else at <= at + 11'd1;
          end else if (!polling_word) polling_word <= in[7];            // a word is waiting for the host
          else begin
            polling_word <= 1'b0;
            case (turn)
              2'd0: begin id <= in; turn <= 2'd1; end
              2'd1: begin x <= in; turn <= 2'd2; end
              default: begin y <= in; turn <= 2'd1; fresh <= 1'b1; end
            endcase
          end
        end
        default: if (!(booted && second)) state <= LOAD;
      endcase
    end
  end
endmodule
