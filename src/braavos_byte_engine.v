/*
 * SPDX-License-Identifier: Apache-2.0
 * BRAAVOS byte-engine: 16-bit load/store machine, 8 registers (r0 = 0), flags Z C N.
 * Code and data share the SRAM (bus addresses 0x0000-0x01FF); IN/OUT reach the CSR
 * bus (0x8000 | port). Fetches ahead: up to DEPTH instructions wait in a queue, an instruction runs in one
 * clock, a load, store, IN or OUT takes the bus next. A taken jump, or a write by anyone to a word that may
 * already have been fetched, empties the queue, so programs see memory exactly as if nothing were fetched early.
 * With `fast` off, as after reset, it fetches only when all else is done: clock for clock the timing of v0.1.
 * See docs/architecture.md section 6 for the ISA.
 */
`default_nettype none

module braavos_byte_engine #(
    parameter DEPTH = 3
) (
    input  wire        clk,
    input  wire        rst,
    input  wire        run,
    input  wire        fast,        // 0: fetch one instruction at a time, as slowly as v0.1 did

    output reg         bus_req,
    output reg         bus_we,
    output reg  [15:0] bus_addr,
    output reg  [15:0] bus_wdata,
    input  wire        bus_gnt,
    input  wire        bus_rvalid,
    input  wire [15:0] bus_rdata,

    input  wire        host_we,     // the host wrote SRAM on the last clock, at host_wa
    input  wire [8:0]  host_wa,
    input  wire [7:0]  events,
    output reg         halted,      // one-cycle pulse when HALT executes
    output wire [8:0]  pc_o
);
  reg [8:0]  pc;            // address of q[0], the next instruction to run
  reg [15:0] q [0:DEPTH-1];
  reg [1:0]  have;          // words in q
  reg        f1, f2;        // a fetch granted one, two clocks ago that is still wanted (reads take two clocks)
  reg        d1, d2;        // the same for a load or IN
  reg        data;          // the request on the bus is a load, store, IN or OUT, not a fetch
  reg        loading;       // a load or IN waits for its value
  wire [15:0] r [0:7];
  reg        fz, fc, fn;
  reg [2:0]  ld_rd;
  reg        slept;         // slow only: the WAITEV in q[0] has stood there for a clock

  wire [15:0] ir = q[0];

  wire [8:0] pc1 = pc + 9'd1;
  assign pc_o = (~fast & have != 2'd0) ? pc1 : pc;       // slow: counted on when the word arrives, as in v0.1

  wire [3:0] op  = ir[15:12];
  wire [2:0] rd  = ir[11:9];
  wire [2:0] rs  = ir[8:6];
  wire [7:0] i8  = ir[7:0];
  wire [15:0] s6 = {{10{ir[5]}}, ir[5:0]};

  wire [15:0] vd = (rd == 3'd0) ? 16'd0 : r[rd];
  wire [15:0] vs = (rs == 3'd0) ? 16'd0 : r[rs];

  // ALU
  reg  [16:0] alu;
  reg         wr_en, set_flags, set_c;
  reg  [15:0] wr_val;
  always @* begin
    alu = 17'd0; wr_en = 1'b0; wr_val = 16'd0; set_flags = 1'b0; set_c = 1'b0;
    case (op)
      4'd0: begin
        set_flags = 1'b1; wr_en = 1'b1;
        case (ir[2:0])
          3'd0: begin alu = {1'b0, vd} + {1'b0, vs}; set_c = 1'b1; end
          3'd1: begin alu = {1'b0, vd} - {1'b0, vs}; set_c = 1'b1; end
          3'd2: alu = {1'b0, vd & vs};
          3'd3: alu = {1'b0, vd | vs};
          3'd4: alu = {1'b0, vd ^ vs};
          3'd5: alu = {1'b0, vd << vs[3:0]};
          3'd6: alu = {1'b0, vd >> vs[3:0]};
          default: alu = {1'b0, vs};
        endcase
        wr_val = alu[15:0];
      end
      4'd1:  begin alu = {1'b0, vs} + {1'b0, s6}; wr_en = 1'b1; wr_val = alu[15:0]; set_flags = 1'b1; set_c = 1'b1; end
      4'd2:  begin wr_en = 1'b1; wr_val = {8'd0, i8}; end
      4'd3:  begin wr_en = 1'b1; wr_val = {i8, vd[7:0]}; end
      4'd9:  begin wr_en = 1'b1; wr_val = {7'd0, pc1}; end                // JAL link
      4'd12: begin alu = {1'b0, vd} - {9'd0, i8}; set_flags = 1'b1; set_c = 1'b1; end
      4'd13: begin alu = {1'b0, vd & {8'd0, i8}}; wr_en = 1'b1; wr_val = alu[15:0]; set_flags = 1'b1; end
      4'd14: begin
        alu = ir[4] ? {1'b0, vd >> ir[3:0]} : {1'b0, vd << ir[3:0]};
        wr_en = 1'b1; wr_val = alu[15:0]; set_flags = 1'b1;
      end
      default: ;
    endcase
  end

  reg br_taken;
  always @* begin
    case (ir[11:8])
      4'd0: br_taken = 1'b1;
      4'd1: br_taken = fz;
      4'd2: br_taken = ~fz;
      4'd3: br_taken = fc;
      4'd4: br_taken = ~fc;
      4'd5: br_taken = fn;
      4'd6: br_taken = ~fn;
      default: br_taken = 1'b0;
    endcase
  end

  wire       on      = run & ~halted;              // run falls a clock after halted, unless a start comes just then
  wire       goes_on = on | ~fast;                 // slow: an instruction already asked for still runs after a stop
  wire       granted = bus_req & bus_gnt;
  wire       mem_op  = (op[3:2] == 2'b01);
  wire       go      = goes_on & (have != 2'd0) & ~(bus_req & data) & ~loading & ~(op == 4'd11 && ((events & i8) == 8'd0 || !(fast | slept)));
  wire       jump    = go & ((op == 4'd8 && br_taken) || op == 4'd9 || op == 4'd10);

  // a write to a word that may have been fetched already
  wire [8:0] own_gap  = bus_addr[8:0] - pc;
  wire [8:0] host_gap = host_wa - pc;
  wire       own_hit  = granted & bus_we & (bus_addr[15:14] == 2'b00) & (own_gap < DEPTH);
  wire       host_hit = host_we & (host_gap < DEPTH);
  wire       flush    = jump | own_hit | host_hit | ~goes_on;

  wire [8:0] pc_n = !go ? pc :
                    !jump ? pc1 :
                    op == 4'd8 ? pc1 + {i8[7], i8} :
                    op == 4'd9 ? ir[8:0] : vs[8:0];

  wire       fetched = granted & ~data;
  wire [1:0] have_n  = flush ? 2'd0 : have + {1'b0, f2} - {1'b0, go};
  wire [2:0] ahead   = flush ? 3'd0 : {1'b0, have_n} + {2'd0, f1} + {2'd0, fetched};   // words from pc_n on, had or coming
  wire [1:0] slot    = have - {1'b0, go};                                  // where the arriving word goes

  wire _unused = &{bus_rvalid, 1'b0};       // reads take two clocks, always

  // slow: nothing in the queue, on its way or on the bus, so the last instruction is over and done with
  wire       quiet   = (have == 2'd0) & ~f1 & ~f2 & ~loading & ~(bus_req & bus_gnt) & ~(bus_req & data);

  // Clocks only where something changes, see braavos_bit_engine.v
  always @(posedge clk) if (rst || go) pc <= rst ? 9'd0 : pc_n;
  always @(posedge clk) if (rst || (go && mem_op)) begin
    bus_wdata <= rst ? 16'd0 : vd; ld_rd <= rst ? 3'd0 : rd;
  end
  always @(posedge clk) if (rst || (go && mem_op) || !(bus_req && data && !bus_gnt))
    bus_addr <= rst ? 16'd0 : !(go && mem_op) ? {7'd0, pc_n + {6'd0, ahead}} : op[1] ? {8'h80, i8} : vs + s6;
  genvar gq, gx;
  assign r[0] = 16'd0;
  generate
    for (gq = 0; gq < DEPTH; gq = gq + 1) begin : g_q
      wire here = f2 && slot == gq[1:0];
      always @(posedge clk) if (rst || here || (go && gq < DEPTH - 1)) q[gq] <= rst ? 16'd0 : here ? bus_rdata : q[(gq + 1) % DEPTH];
    end
    for (gx = 1; gx < 8; gx = gx + 1) begin : g_r
      wire back = d2 && ld_rd == gx[2:0];
      reg [15:0] x;
      assign r[gx] = x;
      always @(posedge clk) if (rst || back || (go && wr_en && rd == gx[2:0])) x <= rst ? 16'd0 : back ? bus_rdata : wr_val;
    end
  endgenerate
  always @(posedge clk) begin
    if (rst) begin
      have <= 2'd0; f1 <= 1'b0; f2 <= 1'b0; d1 <= 1'b0; d2 <= 1'b0; data <= 1'b0; loading <= 1'b0;
      fz <= 1'b0; fc <= 1'b0; fn <= 1'b0;
      bus_req <= 1'b0; bus_we <= 1'b0;
      halted <= 1'b0; slept <= 1'b0;
    end else begin
      halted <= 1'b0;

      slept <= (have != 2'd0) & (op == 4'd11) & ~go;

      // queue
      have <= have_n;
      f1   <= fetched & ~flush;
      f2   <= f1 & ~flush;
      d1   <= granted & data & ~bus_we;
      d2   <= d1;

      // bus: the program's own access first, then the next fetch
      if (go && mem_op) begin
        bus_req <= 1'b1; bus_we <= op[0]; data <= 1'b1;
        loading <= ~op[0];
      end else if (!(bus_req && data && !bus_gnt)) begin
        bus_req <= on & (fast ? ahead < DEPTH : quiet);
        bus_we <= 1'b0; data <= 1'b0;
      end

      // run one instruction
      if (go) begin
        if (set_flags) begin
          fz <= (alu[15:0] == 16'd0);
          fn <= alu[15];
          if (set_c) fc <= alu[16];
        end
        if (op == 4'd15 && ir[0]) halted <= 1'b1;
      end
      if (d2) begin
        fz <= (bus_rdata == 16'd0);
        fn <= bus_rdata[15];
        loading <= 1'b0;
      end
    end
  end
endmodule
