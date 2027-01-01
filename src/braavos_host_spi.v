/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS host port: SPI target (mode 0), oversampled by clk (SCK <= clk/4).
 *   0x02 aH aL  dH dL  dH dL ...   write 16-bit words, address auto-increments
 *   0x03 aH aL  xx     dH dL ...   read 16-bit words after one dummy byte
 *   0x12, 0x13                     the same, but every word at the same address: fills or empties a queue. A word
 *                                  leaves the queue when the host takes its first bit, not before
 *   0x0A, 0x0B, 0x1A, 0x1B         the same as 0x02, 0x03, 0x12, 0x13, but MISO moves after SCK's rise, not after its fall:
 *                                  every bit is there half a period earlier, for a fast host that takes it at the next rise
 * While the host sends the command, the address and the dummy byte, MISO tells how full the queues are (greet).
 * Only the first word of a read burst has side effects (FIFO pops); later words are
 * prefetched speculatively, so read FIFOs one word per transaction.
 * Inputs must already be synchronised to clk.
 */
`default_nettype none

module braavos_host_spi (
    input  wire        clk,
    input  wire        rst,
    input  wire        sck,
    input  wire        csn,
    input  wire        mosi,
    output wire        miso,
    input  wire [31:0] greet,         // four bytes, the first one on top; each byte is taken at one moment

    output reg         bus_req,
    output reg         bus_we,
    output reg  [15:0] bus_addr,
    output reg  [15:0] bus_wdata,
    output reg         bus_spec,      // speculative read (burst prefetch): no side effects
    input  wire        bus_rvalid,
    input  wire [15:0] bus_rdata
);
  reg       sck_d;
  reg [2:0] bit_cnt;
  reg [7:0] sr_in;
  reg [7:0] sr_out;
  reg [7:0] cmd;
  reg [7:0] hi_byte;
  reg [3:0] bidx;          // completed bytes, saturates at 15 (parity kept by the low bit)
  reg [15:0] addr;
  reg [15:0] rbuf, cur;

  wire rise = sck & ~sck_d;
  wire fall = ~sck & sck_d;
  wire [7:0] byte_in = {sr_in[6:0], mosi};
  // 0 0 0 stay early 0 1 read
  wire known = cmd[7:5] == 3'd0 && cmd[2:1] == 2'b01;
  wire is_read = known && cmd[0];
  wire is_write = known && !cmd[0];
  wire stay = cmd[4];
  // An early command counts from its own last bit on
  wire begins = bit_cnt == 3'd7 && byte_in[7:5] == 3'd0 && byte_in[2:1] == 2'b01 && byte_in[3];
  wire early = (bidx == 4'd0) ? begins : known && cmd[3];
  wire next_bit = early ? rise : fall;
  wire next_byte = early ? bit_cnt == 3'd7 : bit_cnt == 3'd0;
  wire [4:0] byte_no = {1'b0, bidx} + {4'd0, early};              // of the byte that begins now
  wire _unused = &{sr_in[7], cur[15:8], 1'b0};

  assign miso = sr_out[7];

  always @(posedge clk) begin
    if (rst) begin
      sck_d <= 1'b0; bit_cnt <= 3'd0; sr_in <= 8'd0; sr_out <= 8'd0; cmd <= 8'd0;
      hi_byte <= 8'd0; bidx <= 4'd0; addr <= 16'd0; rbuf <= 16'd0; cur <= 16'd0;
      bus_req <= 1'b0; bus_we <= 1'b0; bus_addr <= 16'd0; bus_wdata <= 16'd0;
      bus_spec <= 1'b0;
    end else begin
      sck_d   <= sck;
      bus_req <= 1'b0;
      if (bus_rvalid) rbuf <= bus_rdata;

      if (csn) begin
        bit_cnt <= 3'd0;
        bidx    <= 4'd0;
        sr_out  <= greet[31:24];
      end else begin
        if (rise) begin
          sr_in   <= byte_in;
          bit_cnt <= bit_cnt + 3'd1;
          if (bit_cnt == 3'd7) begin
            bidx <= (bidx == 4'd15) ? 4'd14 : bidx + 4'd1;   // saturate, keeping parity
            case (bidx)
              4'd0: cmd <= byte_in;
              4'd1: addr[15:8] <= byte_in;
              4'd2: begin
                addr[7:0] <= byte_in;
                if (is_read) begin
                  // a queue is looked at when byte 3 has said how full it is, not before: a word may come in between
                  bus_req <= !stay; bus_we <= 1'b0; bus_addr <= {addr[15:8], byte_in}; bus_spec <= 1'b0;
                  addr <= {addr[15:8], byte_in} + {15'd0, ~stay};
                end
              end
              default: begin
                if (is_write) begin
                  if (bidx[0]) hi_byte <= byte_in;           // 3, 5, 7 ...: high byte
                  else begin                                  // 4, 6, 8 ...: low byte, write
                    bus_req <= 1'b1; bus_we <= 1'b1; bus_addr <= addr;
                    bus_wdata <= {hi_byte, byte_in};
                    addr <= addr + {15'd0, ~stay};
                  end
                end
              end
            endcase
          end
          // A queue: the word on its way is taken with its first bit, the next one is looked at with its ninth
          if (is_read && stay && bidx >= 4'd4 && bit_cnt == 3'd0) begin
            bus_req <= 1'b1; bus_we <= 1'b0; bus_addr <= addr; bus_spec <= bidx[0];
          end
        end
        if (next_bit) begin
          if (next_byte && byte_no < 5'd4) begin
            case (byte_no[1:0])
              2'd0:    sr_out <= greet[31:24];
              2'd1:    sr_out <= greet[23:16];
              2'd2:    sr_out <= early && is_write ? greet[31:24] : greet[15:8];   // byte 0 came before the command, too late for a fast host
              default: sr_out <= greet[7:0];
            endcase
            if (byte_no[1:0] == 2'd3 && is_read && stay) begin
              bus_req <= 1'b1; bus_we <= 1'b0; bus_addr <= early ? {addr[15:8], byte_in} : addr; bus_spec <= 1'b1;
            end
          end else if (next_byte && is_read) begin
            if (!byte_no[0]) begin
              // next byte is a high byte: take the prefetched word, fetch the following one
              cur    <= rbuf;
              sr_out <= rbuf[15:8];
              if (!stay) begin
                bus_req <= 1'b1; bus_we <= 1'b0; bus_addr <= addr; bus_spec <= 1'b1;
                addr   <= addr + 16'd1;
              end
            end else begin
              sr_out <= cur[7:0];
            end
          end else begin
            sr_out <= {sr_out[6:0], 1'b0};
          end
        end
      end
    end
  end
endmodule
