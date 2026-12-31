/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS mid-plane CRC/LFSR unit. Width 1..32, any polynomial, normal or reflected.
 * Updated one bit per strobe from a bit-engine tap, or one bit per clock for 8 clocks
 * after the byte-engine/host writes FEED (CFG bit 15 reads 1 while busy).
 * Reflected mode expects the reflected polynomial.
 *   +0 CFG   [4:0] width-1, [5] reflect, [6] enable tap, [8:7] engine, [9] 0 tx / 1 rx tap,
 *            [10] feed LSB first, [11] +7 is SEARCH instead of FEED, [12] the engine sees the checksum inverted
 *   +1/+2 POLY lo/hi   +3/+4 INIT lo/hi   +5/+6 VALUE lo/hi (write sets)   +7 FEED byte
 *   +7 SEARCH [13:0] how many places. Steps VALUE with zeros, one place per clock, until it equals INIT. Put into INIT what
 *      damage did to the checksum and into VALUE what a flip of the last bit does: the count that is left is then the place
 *      of the flipped bit, from 1 for the first. 0: nowhere. Bit 15 reads 1 while it searches.
 */
`default_nettype none

module braavos_crc #(parameter SEARCH = 1) (
    input  wire        clk,
    input  wire        rst,
    input  wire        csr_we,
    input  wire [2:0]  csr_addr,
    input  wire [15:0] csr_wdata,
    output reg  [15:0] csr_rdata,

    input  wire [3:0]  tx_v, tx_bit, rx_v, rx_bit, init_tx, init_rx,
    // The checksum as it goes over the wire, for the engine and direction that this unit follows.
    // A strobe moves on to the next bit, which is there on the second clock after it.
    input  wire [3:0]  tx_sum_v, rx_sum_v,
    output wire [3:0]  tx_sum, rx_sum
);
  reg [12:0] cfg;
  reg [13:0] left;
  reg [31:0] poly, init, crc;

  wire [4:0] wm1     = cfg[4:0];
  wire       reflect = cfg[5];
  wire       tap_en  = cfg[6];
  wire [1:0] eng     = cfg[8:7];
  wire       dir_rx  = cfg[9];

  wire [31:0] mask = (wm1 == 5'd31) ? 32'hFFFF_FFFF : ((32'd1 << (wm1 + 5'd1)) - 32'd1);

  // Everything it uses is an argument, so that a simulator re-evaluates it when only the setup changes
  function [31:0] step;
    input [31:0] c, pol, msk;
    input [4:0]  top;
    input        refl, bitv;
    reg          fb;
    begin
      if (refl) begin
        fb   = c[0] ^ bitv;
        step = ({1'b0, c[31:1]} ^ (fb ? pol : 32'd0)) & msk;
      end else begin
        fb   = c[top] ^ bitv;
        step = ((c << 1) ^ (fb ? pol : 32'd0)) & msk;
      end
    end
  endfunction

  // The tap is registered: the CRC follows the engine by one clock, off its critical path
  reg  tap_v, tap_bit, tap_ini, tap_sum;
  always @(posedge clk) begin
    if (rst) begin
      tap_v <= 1'b0; tap_bit <= 1'b0; tap_ini <= 1'b0; tap_sum <= 1'b0;
    end else begin
      tap_v   <= tap_en & (dir_rx ? rx_v[eng] | rx_sum_v[eng] : tx_v[eng] | tx_sum_v[eng]);
      tap_sum <=           dir_rx ? rx_sum_v[eng] : tx_sum_v[eng];
      tap_bit <=           dir_rx ? rx_bit[eng]  : tx_bit[eng];
      tap_ini <= tap_en & (dir_rx ? init_rx[eng] : init_tx[eng]);
    end
  end

  // Fed with the bit that is about to leave, the register only shifts
  wire       top     = reflect ? crc[0] : crc[wm1];
  assign     tx_sum  = {3'd0, tap_en & ~dir_rx & (top ^ cfg[12])} << eng;
  assign     rx_sum  = {3'd0, tap_en &  dir_rx & (top ^ cfg[12])} << eng;

  // One shared step: the engine tap has priority, a byte feed proceeds when the tap is idle
  reg  [7:0] feed_sr;
  reg  [3:0] feed_cnt;
  wire       feed_bit = cfg[10] ? feed_sr[0] : feed_sr[7];
  wire       feed_go  = (feed_cnt != 4'd0) & ~tap_v;
  wire       search   = (SEARCH != 0) & cfg[11] & (left != 14'd0) & (crc != init);
  wire [31:0] crc_next = step(crc, poly, mask, wm1, reflect, tap_v ? (tap_sum ? top : tap_bit) : feed_bit & ~search);

  // clocks only where something changes, see braavos_bit_engine.v
  always @(posedge clk) if (rst || (csr_we && csr_addr == 3'd0)) cfg <= rst ? 13'd0 : {csr_wdata[12:11] & {1'b1, (SEARCH != 0)}, csr_wdata[10:0]};
  always @(posedge clk) if (rst || (csr_we && csr_addr == 3'd1)) poly[15:0]  <= rst ? 16'd0 : csr_wdata;
  always @(posedge clk) if (rst || (csr_we && csr_addr == 3'd2)) poly[31:16] <= rst ? 16'd0 : csr_wdata;
  always @(posedge clk) if (rst || (csr_we && csr_addr == 3'd3)) init[15:0]  <= rst ? 16'd0 : csr_wdata;
  always @(posedge clk) if (rst || (csr_we && csr_addr == 3'd4)) init[31:16] <= rst ? 16'd0 : csr_wdata;
  always @(posedge clk) if (rst || tap_ini || tap_v || feed_go || search || csr_we) begin
    if (rst) begin
      left <= 14'd0; crc <= 32'd0; feed_sr <= 8'd0; feed_cnt <= 4'd0;
    end else begin
      if (tap_ini)                crc <= init & mask;
      else if (tap_v || feed_go || search) crc <= crc_next;
      if (search)                 left <= left - 14'd1;
      if (feed_go) begin
        feed_cnt <= feed_cnt - 4'd1;
        feed_sr  <= cfg[10] ? {1'b0, feed_sr[7:1]} : {feed_sr[6:0], 1'b0};
      end
      if (csr_we) begin
        case (csr_addr)
          3'd5: begin crc[15:0] <= csr_wdata; left <= 14'd0; end      // ends an old search
          3'd6: crc[31:16]  <= csr_wdata;
          3'd7: if ((SEARCH != 0) & cfg[11]) left <= csr_wdata[13:0];
                else begin feed_sr <= csr_wdata[7:0]; feed_cnt <= 4'd8; end
          default: ;
        endcase
      end
    end
  end

  always @* begin
    case (csr_addr)
      3'd0: csr_rdata = {(feed_cnt != 4'd0), 2'd0, cfg};
      3'd1: csr_rdata = poly[15:0];
      3'd2: csr_rdata = poly[31:16];
      3'd3: csr_rdata = init[15:0];
      3'd4: csr_rdata = init[31:16];
      3'd5: csr_rdata = crc[15:0];
      3'd6: csr_rdata = crc[31:16];
      default: csr_rdata = (SEARCH != 0) & cfg[11] ? {search, 1'b0, left} : 16'd0;
    endcase
  end
endmodule
