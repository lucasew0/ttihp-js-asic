/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS feeder: moves words between the SRAM and the engines' queues without the byte-engine.
 * CH channels, each tied to one engine and one direction, share one state machine. It takes the bus only on
 * clocks when neither the host nor the byte-engine wants it, so it never delays either of them.
 * One word takes 5 clocks. See docs/architecture.md section 6.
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

  reg [1:0]  state, ch;
  reg [15:0] hold;

  // The channel after the last one served that can move a word now
  wire [3:0] want;
  genvar g;
  generate
    for (g = 0; g < 4; g = g + 1) begin : g_want
      if (g < CH) begin : g_on
        assign want[g] = run[g] & (dir[g] ? rx_avail[eng[g]] : tx_space[eng[g]]);
      end else begin : g_off
        assign want[g] = 1'b0;
      end
    end
  endgenerate
  wire [1:0] c1 = ch + 2'd1, c2 = ch + 2'd2, c3 = ch + 2'd3;
  wire [1:0] pick = want[c1] ? c1 : want[c2] ? c2 : want[c3] ? c3 : ch;

  // The access: the queue side also needs the queue to be ready on this very clock
  wire        d     = dir[ch];
  wire        queue = (state == S_READ) == d;
  wire        ready = d ? rx_avail[eng[ch]] : tx_space[eng[ch]];
  wire [15:0] at_queue = {8'h80, 1'b0, eng[ch], 4'b0110, d};       // CSR 12 (TX) or 13 (RX) of the engine
  assign bus_req   = ((state == S_READ) | (state == S_WRITE)) & bus_free & (~queue | ready);
  assign bus_we    = (state == S_WRITE);
  assign bus_addr  = queue ? at_queue : {7'd0, addr[ch]};
  assign bus_wdata = hold;
  assign done      = |fin;

  wire [8:0] mask = (ring[ch] == 3'd0) ? 9'h1FF : ((9'd2 << ring[ch]) - 9'd1);
  wire [8:0] next = (addr[ch] & ~mask) | ((addr[ch] + 9'd1) & mask);
  wire       moved = (state == S_WRITE) & bus_req;
  wire       ours  = ({1'b0, csr_addr[3:2]} < CH);

  integer i;
  always @(posedge clk) begin
    if (rst) begin
      state <= S_PICK; ch <= 2'd0; hold <= 16'd0;
      run <= {CH{1'b0}}; fin <= {CH{1'b0}}; endless <= {CH{1'b0}}; dir <= {CH{1'b0}};
      for (i = 0; i < CH; i = i + 1) begin
        eng[i] <= 2'd0; ring[i] <= 3'd0; addr[i] <= 9'd0; left[i] <= 9'd0;
      end
    end else begin
      case (state)
        S_PICK:  if (want[pick]) begin ch <= pick; state <= S_READ; end
        S_READ:  if (bus_req) state <= S_DATA; else if (queue & ~ready) state <= S_PICK;
        S_DATA:  if (bus_rvalid) begin hold <= bus_rdata; state <= S_WRITE; end
        default: if (bus_req | (queue & ~ready)) state <= S_PICK;   // someone else filled the queue: read the word again later
      endcase
      if (moved) begin
        addr[ch] <= next;
        if (!endless[ch]) begin
          left[ch] <= left[ch] - 9'd1;
          if (left[ch] == 9'd1) begin run[ch] <= 1'b0; fin[ch] <= 1'b1; end
        end
      end
      if (csr_we && ours) begin
        case (csr_addr[1:0])
          2'd0: begin
            run[csr_addr[3:2]] <= csr_wdata[7];
            fin[csr_addr[3:2]] <= 1'b0;
            if (csr_wdata[7]) begin              // a stop leaves the rest alone: a word may still be on its way
              eng[csr_addr[3:2]]     <= csr_wdata[1:0];
              dir[csr_addr[3:2]]     <= csr_wdata[2];
              endless[csr_addr[3:2]] <= csr_wdata[3];
              ring[csr_addr[3:2]]    <= csr_wdata[6:4];
            end
          end
          2'd1: addr[csr_addr[3:2]] <= csr_wdata[8:0];
          2'd2: left[csr_addr[3:2]] <= csr_wdata[8:0];
          default: ;
        endcase
      end
    end
  end

  wire [1:0] cr = csr_addr[3:2];
  always @* begin
    csr_rdata = 16'd0;
    if (ours) case (csr_addr[1:0])
      2'd0: csr_rdata = {6'd0, fin[cr], (state != S_PICK) & (ch == cr), run[cr], ring[cr], endless[cr], dir[cr], eng[cr]};
      2'd1: csr_rdata = {7'd0, addr[cr]};
      2'd2: csr_rdata = {7'd0, left[cr]};
      default: ;
    endcase
  end
endmodule
