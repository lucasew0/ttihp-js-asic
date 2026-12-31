/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS host port: SPI target (mode 0), oversampled by clk (SCK <= clk/4).
 *   0x02 aH aL  dH dL  dH dL ...   write 16-bit words, address auto-increments
 *   0x03 aH aL  xx     dH dL ...   read 16-bit words after one dummy byte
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
    output reg  [7:0]  cmd,           // the first byte of the transaction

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
  reg [7:0] hi_byte;
  reg [3:0] bidx;          // completed bytes, saturates at 15 (parity kept by the low bit)
  reg [15:0] addr;
  reg [15:0] rbuf, cur;

  wire rise = sck & ~sck_d;
  wire fall = ~sck & sck_d;
  wire [7:0] byte_in = {sr_in[6:0], mosi};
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
        sr_out  <= 8'd0;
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
                if (cmd == 8'h03) begin
                  bus_req <= 1'b1; bus_we <= 1'b0; bus_addr <= {addr[15:8], byte_in}; bus_spec <= 1'b0;
                  addr <= {addr[15:8], byte_in} + 16'd1;
                end
              end
              default: begin
                if (cmd == 8'h02) begin
                  if (bidx[0]) hi_byte <= byte_in;           // 3, 5, 7 ...: high byte
                  else begin                                  // 4, 6, 8 ...: low byte, write
                    bus_req <= 1'b1; bus_we <= 1'b1; bus_addr <= addr;
                    bus_wdata <= {hi_byte, byte_in};
                    addr <= addr + 16'd1;
                  end
                end
              end
            endcase
          end
        end
        if (fall) begin
          if (bit_cnt == 3'd0 && cmd == 8'h03 && bidx >= 4'd4) begin
            if (!bidx[0]) begin
              // next byte is a high byte: take the prefetched word, fetch the following one
              cur    <= rbuf;
              sr_out <= rbuf[15:8];
              bus_req <= 1'b1; bus_we <= 1'b0; bus_addr <= addr; bus_spec <= 1'b1;
              addr   <= addr + 16'd1;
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

/*
 * The chip as its own host: reads a program image from an ordinary SPI flash (command 0x03, clk/8) on the pins of
 * Tiny Tapeout's QSPI Pmod and plays it into the host port, as if a computer were sending it.
 *   uio0 CS_n, uio1 data to the flash, uio2 data from the flash, uio3 SCK, uio5 to uio7 high (HOLD, the Pmod's RAMs);
 *   uio4 is left alone (WP doesn't matter for reading)
 * First eight ones: a flash that another project of the same chip left in continuous quad reading wakes up from it.
 * Image n lies at n * 4096. It is made of blocks of 32 bytes: 02 aH aL as for the host port, room for 14 words, CRC-8
 * (polynomial 0x07) of the 31 bytes before. The upper half of the first byte says how many words count, the rest is
 * filled with 0. A block can read, too (03), for what a read does. A first byte of 0xFF ends the image.
 * What it is to start, it starts at the end (G_CTRL without bits 15 and 14), when the pins are free again, and only if every block was right.
 * Begins when CS_n is low and SCK is high at the host port as the reset ends, which no host in mode 0 does (image
 * ui[4:0], again and again until one arrives whole), or by a write to CSR BOOT (image 0 to 255, one try).
 */
module braavos_alone (
    input  wire        clk,
    input  wire        rst,
    input  wire        strap,         // the host port's pins ask for it
    input  wire        csn_pin,
    input  wire [4:0]  pick,
    input  wire        go,            // CSR write
    input  wire [7:0]  go_image,
    input  wire        later,         // a write of G_CTRL that waits for the end: these five
    input  wire [4:0]  later_what,
    input  wire [4:0]  never,         // a stop takes back what was put off
    output reg  [4:0]  start,
    input  wire        data,          // from the flash, synchronised
    input  wire [7:0]  cmd,           // first byte of the block, as the host port got it
    output wire        port_sck,      // to the host port
    output wire        port_csn,
    output wire        port_mosi,
    output reg         busy,
    output reg         ok,            // the last one arrived whole
    output wire        away,          // the pin CS_n does not reach the host port
    output reg         again,         // the try that the pins had asked for went wrong: what it wrote is taken back by a reset of the chip
    output reg         f_on,          // the flash's pins are ours
    output reg         f_csn,
    output reg         f_sck,
    output reg         f_out
);
  reg        ask;                     // begin when the pins say so: after a reset, and after a failure
  reg        lead;                    // sending the command
  reg [10:0] cnt;                     // 8 clocks a bit
  reg [7:0]  image;
  reg [7:0]  crc;
  reg [3:0]  words;                   // of this block
  reg [4:0]  what;                    // to be started at the end: byte-engine, bit-engines
  reg        hold;

  wire [7:0] slot = cnt[10:3];
  wire [2:0] tick = cnt[2:0];
  wire       take = busy & ~lead & (tick == 3'd6);
  wire [7:0] crc_next = {crc[6:0], 1'b0} ^ ((crc[7] ^ data) ? 8'h07 : 8'h00);
  wire       hurt = (slot == 8'd255) & (tick == 3'd7) & (crc != 8'd0);
  wire       over = (slot == 8'd8) & (tick == 3'd0) & (cmd[7:1] != 7'd1);
  wire       whole = ok & (cmd == 8'h0F);

  assign port_sck = ~(cnt[2] ^ cnt[1]) & ~lead;                  // rises at tick 6
  // The port sees one transaction a block, cut off after its last word; the flash sees one long read
  assign port_csn = lead | (tick == 3'd3 && (slot == 8'd0 || (slot[3:0] == 4'd8 && slot[7:4] == words + 4'd1)));
  assign port_mosi = data & (slot >= 8'd4);
  assign away     = busy | hold;
  wire       apart = lead & (slot < 8'd8 || slot[7:3] == 5'd2);   // CS_n high: before the ones, and between them and the command

  always @(posedge clk) begin
    if (rst) begin
      busy <= 1'b0; ok <= 1'b0; ask <= 1'b1; hold <= 1'b0;
      again <= 1'b0; lead <= 1'b0; cnt <= 11'd0; image <= 8'd0; crc <= 8'd0; words <= 4'd0;
      what <= 5'd0; start <= 5'd0;
      f_on <= 1'b0; f_csn <= 1'b1; f_sck <= 1'b0; f_out <= 1'b0;
    end else begin
      start <= 5'd0;
      hold  <= busy | (hold & ~csn_pin);                          // a host that is in the middle of something waits for its next CS_n
      f_on  <= busy | (f_on & ~f_csn);                            // one clock longer, so that CS_n is let go high
      again <= 1'b0;
      f_csn <= ~busy | apart;
      f_sck <= busy & tick[2] & ~apart;
      f_out <= lead & (slot < 8'd16 || slot == 8'd30 || slot == 8'd31 || (slot >= 8'd36 && slot < 8'd44 && image[3'd3 - slot[2:0]]));
      if (!busy) begin
        ask <= ask & strap;
        if (go || (ask & strap)) begin
          busy <= 1'b1; lead <= 1'b1; cnt <= 11'd0; ok <= 1'b0; crc <= 8'd0;
          image <= go ? go_image : {3'd0, pick};
          ask <= ~go;
          what <= 5'd0;
        end
      end else begin
        cnt <= cnt + 11'd1;
        what <= (what & ~never) | (later ? later_what : 5'd0);
        if (lead && slot == 8'd55 && tick == 3'd7) begin lead <= 1'b0; cnt <= 11'd0; end
        if (take) crc <= crc_next;
        if (take && slot < 8'd4) words <= {words[2:0], data};
        if (!lead) begin
          if (hurt) begin busy <= 1'b0; ok <= 1'b0; again <= ask; end
          else if (slot == 8'd255 && tick == 3'd7) ok <= 1'b1;
          if (over) begin
            busy <= 1'b0; ok <= whole; again <= ask & ~whole; ask <= ask & ~whole;
            if (whole) start <= what;
          end
        end
      end
    end
  end
endmodule
