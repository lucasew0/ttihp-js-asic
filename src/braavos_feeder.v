/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS feeder: moves words between the SRAM and the engines' queues without the byte-engine.
 * CH channels, each tied to one engine and one direction, share one state machine. It takes the bus only on
 * clocks when neither the host nor the byte-engine wants it, so it never delays either of them.
 * One word takes 5 clocks. See docs/architecture.md section 6.
 *
 * A channel can also look things up: a word that its engine receives is an address, and the word of memory at that
 * place is in the TX queue 3 clocks later. The channel next to it (0 and 1, 2 and 3) sends the words that follow.
 *
 * With HOLD, channel 0 (sending) and channel 1 (receiving, ENDLESS) remember where the last message that counts ended.
 * The engine says KEEP after a good message and UNDO after a bad or a refused one: the channel then goes back to that place.
 */
`default_nettype none

module braavos_feeder #(parameter CH = 4) (
    input  wire        clk,
    input  wire        rst,

    input  wire        csr_we,        // write to one of our registers
    input  wire [3:0]  csr_addr,      // [3:2] channel, [1:0] register
    input  wire [15:0] csr_wdata,
    output reg  [15:0] csr_rdata,

    input  wire [3:0]  tx_space,      // per engine: room in the TX queue, a word in the RX queue
    input  wire [3:0]  rx_avail,

    // What the engines say about the message, and the words in their queues
    input  wire [3:0]  tx_keep, rx_keep, tx_undo, rx_undo,
    input  wire [11:0] tx_level, rx_level,

    // Looking up: straight from an RX queue, and straight into a TX queue
    input  wire [35:0] rx_head,       // the low 9 bits of the oldest word of each engine
    input  wire        look_free,     // nobody else reads or writes over the bus on this clock
    output wire        look_req,      // read the memory at look_addr, instead of a bus access
    output wire [8:0]  look_addr,
    output wire [3:0]  rx_take,       // that word is used
    output wire [3:0]  tx_clear,      // throw away what is left of the last answer
    output wire [3:0]  tx_put,        // bus_rdata is the answer

    output wire        bus_req,
    output wire        bus_we,
    output wire [15:0] bus_addr,
    output wire [15:0] bus_wdata,
    input  wire        bus_free,      // nobody else has the bus on this clock
    input  wire        bus_rvalid,
    input  wire [15:0] bus_rdata,

    output wire        done           // a channel has moved its last word and was not restarted yet
);
  localparam S_PICK = 2'd0, S_READ = 2'd1, S_DATA = 2'd2, S_WRITE = 2'd3;

  reg [CH-1:0] run, fin, endless, dir;     // dir: 0 SRAM to TX queue, 1 RX queue to SRAM
  reg [1:0]    eng  [0:CH-1];
  reg [2:0]    ring [0:CH-1];              // 0: no ring, n: the address stays inside 2^(n+1) words
  reg [8:0]    addr [0:CH-1];
  reg [8:0]    left [0:CH-1];              // 0 stands for 512
  reg [CH-1:0] look;                       // a word from `eng` is an address, the answer goes to engine `to`
  reg [1:0]    to   [0:CH-1];
  reg [1:0]    keeps;                      // HOLD, channels 0 and 1
  reg [8:0]    kept0, kept1;               // up to here every message counts

  reg [1:0]  state, ch;
  reg [15:0] hold;

  // The channel after the last one served that can move a word now
  wire [3:0] want, asked;
  genvar g;
  generate
    for (g = 0; g < 4; g = g + 1) begin : g_want
      if (g < CH) begin : g_on
        assign want[g] = run[g] & ~look[g] & (dir[g] ? rx_avail[eng[g]] : tx_space[eng[g]]);
        assign asked[g] = run[g] & look[g] & rx_avail[eng[g]];
      end else begin : g_off
        assign want[g] = 1'b0;
        assign asked[g] = 1'b0;
      end
    end
  endgenerate
  wire [1:0] c1 = ch + 2'd1, c2 = ch + 2'd2, c3 = ch + 2'd3;
  wire [1:0] pick = want[c1] ? c1 : want[c2] ? c2 : want[c3] ? c3 : ch;

  // Looking up goes before moving. The answer is back two clocks after the question went to the memory.
  function [8:0] changing;                   // the address bits that change in a ring of 2^(n+1) words
    input [2:0] n;
    begin changing = (n == 3'd0) ? 9'h1FF : ((9'd2 << n) - 9'd1); end
  endfunction
  function [8:0] after;
    input [8:0] a;
    input [2:0] n;
    begin after = (a & ~changing(n)) | ((a + 9'd1) & changing(n)); end
  endfunction
  wire [1:0] q    = asked[0] ? 2'd0 : asked[1] ? 2'd1 : asked[2] ? 2'd2 : 2'd3;
  wire       ask  = |asked & look_free;
  wire [8:0] head = rx_head[9*eng[q] +: 9];
  wire [8:0] place = (addr[q] & ~changing(ring[q])) | (head & changing(ring[q]));
  wire [1:0] rest = q ^ 2'd1;              // sends what follows the first word
  wire       more = endless[q] | (left[q] != 9'd1);
  reg        ask1, ask2, step1;           // step1: `rest1` is still at the first word
  reg [1:0]  to1, to2, rest1;
  assign look_req  = ask;
  assign look_addr = place;
  assign rx_take  = {3'd0, ask} << eng[q];
  assign tx_clear = {3'd0, ask} << to[q];
  assign tx_put   = {3'd0, ask2} << to2;

  // Keep and undo act a clock later, off the engines' decoders. The queues have not moved on by then: words that the
  // engine pulls or pushes on that clock belong to the next message and show one clock later still.
  reg  [3:0] tkeep, rkeep, tundo, rundo;
  wire       pair = look[1:0] == 2'd0;      // not while these two look things up
  wire       on0 = pair & keeps[0] & (run[0] | fin[0]), on1 = pair & keeps[1] & (run[1] | fin[1]);
  wire [1:0] undo  = {on1 & rundo[eng[1]], on0 & tundo[eng[0]]};
  // Where the message that is over ended: before the words that wait in the TX queue, or after those in the RX queue or on their way
  wire [8:0] mark0 = addr[0] - {6'd0, tx_level[3*eng[0] +: 3]};
  wire [8:0] mark1 = addr[1] + {6'd0, rx_level[3*eng[1] +: 3]} + {8'd0, state[1] & (ch == 2'd1)};
  wire [8:0] rim0  = changing(ring[0]), rim1 = changing(ring[1]);
  wire [8:0] again = (addr[0] - kept0) & rim0;     // words to send again
  wire dropped = ~ch[1] & undo[ch[0]] & (state != S_PICK);     // the word on its way belongs to the message that never happened

  // The access: the queue side also needs the queue to be ready on this very clock
  wire        d     = dir[ch];
  wire        queue = (state == S_READ) == d;
  wire        ready = d ? rx_avail[eng[ch]] : tx_space[eng[ch]];
  wire [15:0] at_queue = {8'h80, 1'b0, eng[ch], 4'b0110, d};       // CSR 12 (TX) or 13 (RX) of the engine
  wire        move  = ((state == S_READ) | (state == S_WRITE)) & bus_free & ~ask & ~dropped & (~queue | ready);
  assign bus_req   = move;
  assign bus_we    = (state == S_WRITE);
  assign bus_addr  = queue ? at_queue : {7'd0, addr[ch]};
  assign bus_wdata = hold;
  assign done      = |fin;

  wire       moved = (state == S_WRITE) & move;
  wire       ours  = ({1'b0, csr_addr[3:2]} < CH);

  wire       csr_c = csr_we && ours && csr_addr[1:0] == 2'd0;      // a write to CTRL
  wire       csr_g = csr_c && csr_wdata[7];                        // that starts: a stop leaves the rest alone, a word may still be on its way

  always @(posedge clk) begin
    if (rst) begin
      state <= S_PICK; ch <= 2'd0;
      run <= {CH{1'b0}}; fin <= {CH{1'b0}};
      tkeep <= 4'd0; rkeep <= 4'd0; tundo <= 4'd0; rundo <= 4'd0;
      ask1 <= 1'b0; ask2 <= 1'b0; to1 <= 2'd0; to2 <= 2'd0; step1 <= 1'b0; rest1 <= 2'd0;
    end else begin
      case (state)
        S_PICK:  if (want[pick]) begin ch <= pick; state <= S_READ; end
        S_READ:  if (move) state <= S_DATA; else if (queue & ~ready) state <= S_PICK;
        S_DATA:  if (bus_rvalid & ~ask2) state <= S_WRITE;
        default: if (move | (queue & ~ready)) state <= S_PICK;   // someone else filled the queue: read the word again later
      endcase
      if (moved && !endless[ch] && left[ch] == 9'd1) begin run[ch] <= 1'b0; fin[ch] <= ~(run[ch ^ 2'd1] & look[ch ^ 2'd1]); end
      tkeep <= tx_keep; rkeep <= rx_keep; tundo <= tx_undo; rundo <= rx_undo;
      if (dropped) state <= S_PICK;
      ask1 <= ask; to1 <= to[q];
      ask2 <= ask1; to2 <= to1;
      step1 <= ask & more; rest1 <= rest;
      if (undo[0]) begin run[0] <= 1'b1; fin[0] <= 1'b0; end
      if (ask) begin                             // the old answer ends here, wherever it is
        if (((state == S_PICK) ? pick : ch) == rest) state <= S_PICK;
        run[rest] <= more;
      end
      if (csr_c) begin run[csr_addr[3:2]] <= csr_wdata[7]; fin[csr_addr[3:2]] <= 1'b0; end
    end
  end

  // Clocks only where something changes, see braavos_bit_engine.v
  always @(posedge clk) if (rst || (state == S_DATA && bus_rvalid && !ask2)) hold <= rst ? 16'd0 : bus_rdata;
  wire k0 = csr_we && ours && csr_addr == 4'b0001, k1 = csr_we && ours && csr_addr == 4'b0101;
  wire keep0 = on0 & tkeep[eng[0]], keep1 = on1 & rkeep[eng[1]];
  always @(posedge clk) if (rst || k0 || keep0) kept0 <= rst ? 9'd0 : k0 ? csr_wdata[8:0] : (addr[0] & ~rim0) | (mark0 & rim0);
  always @(posedge clk) if (rst || k1 || keep1) kept1 <= rst ? 9'd0 : k1 ? csr_wdata[8:0] : (addr[1] & ~rim1) | (mark1 & rim1);
  always @(posedge clk) if (rst || (csr_g && !csr_addr[3])) begin
    if (rst) keeps <= 2'd0; else keeps[csr_addr[2]] <= csr_wdata[13];
  end
  genvar gc;
  generate
    for (gc = 0; gc < CH; gc = gc + 1) begin : g_ch
      wire me    = csr_addr[3:2] == gc[1:0];
      wire mine  = csr_we && ours && me;
      wire past  = moved && ch == gc[1:0];
      wire step  = step1 && rest1 == gc[1:0];     // a clock later, to keep the path from the RX queue short
      wire next  = ask && more && rest == gc[1:0];
      wire back  = gc < 2 && undo[gc % 2];
      always @(posedge clk) if (rst || past || step || back || next || (mine && csr_addr[1:0] == 2'd1))
        if (rst)                                    addr[gc] <= 9'd0;
        else if (mine && csr_addr[1:0] == 2'd1)     addr[gc] <= csr_wdata[8:0];
        else if (next)                              addr[gc] <= place;
        else if (back)                              addr[gc] <= gc == 0 ? kept0 : kept1;
        else                                        addr[gc] <= after(addr[gc], ring[gc]);
      wire more_left = gc == 0 && undo[0] && !endless[0];
      always @(posedge clk) if (rst || (past && !endless[gc]) || more_left || next || (mine && csr_addr[1:0] == 2'd2))
        if (rst)                                    left[gc] <= 9'd0;
        else if (mine && csr_addr[1:0] == 2'd2)     left[gc] <= csr_wdata[8:0];
        else if (next)                              left[gc] <= left[q] - 9'd1;
        else if (more_left)                         left[gc] <= left[gc] + again;
        else                                        left[gc] <= left[gc] - 9'd1;
      always @(posedge clk) if (rst || next || (csr_g && me)) begin
        eng[gc]     <= rst ? 2'd0 : csr_g && me ? csr_wdata[1:0] : to[q];
        dir[gc]     <= rst ? 1'b0 : csr_g && me & csr_wdata[2];
        endless[gc] <= rst ? 1'b0 : csr_g && me ? csr_wdata[3]   : endless[q];
        ring[gc]    <= rst ? 3'd0 : csr_g && me ? csr_wdata[6:4] : ring[q];
      end
      always @(posedge clk) if (rst || (csr_g && me)) begin
        look[gc] <= rst ? 1'b0 : csr_wdata[10];
        to[gc]   <= rst ? 2'd0 : csr_wdata[12:11];
      end
    end
  endgenerate

  wire [1:0] cr = csr_addr[3:2];
  always @* begin
    csr_rdata = 16'd0;
    if (ours) case (csr_addr[1:0])
      2'd0: csr_rdata = {2'd0, ~cr[1] & keeps[cr[0]], to[cr], look[cr], fin[cr], (state != S_PICK) & (ch == cr), run[cr], ring[cr], endless[cr], dir[cr], eng[cr]};
      2'd1: csr_rdata = {7'd0, addr[cr]};
      2'd2: csr_rdata = {7'd0, left[cr]};
      default: csr_rdata = {7'd0, cr == 2'd0 ? kept0 : cr == 2'd1 ? kept1 : 9'd0};
    endcase
  end
endmodule
