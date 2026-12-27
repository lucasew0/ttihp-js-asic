// SPDX-License-Identifier: Apache-2.0
// One private 256 x 16 SRAM supplies serial data for two programmable pin phases.
// Host and byte-engine writes use the idle port. A word boundary never costs an issue slot.
`default_nettype none
module braavos_symbol_bank (
    input wire clk, rst, start, stop,
    input wire data_write, cfg_write,
    input wire [8:0] word_addr,
    input wire [2:0] cfg_addr,
    input wire [15:0] wdata,
    output reg busy,
    output reg [1:0] claim,
    output reg [1:0] level
);
    reg [11:0] last_bit, cursor;
    reg two_phases, phase_b, saved_bit, ending;
    reg [1:0] idle_level;
    reg [7:0] levels, fraction;
    reg [8:0] wait_clocks;
    reg [15:0] durations [0:3];
    wire [15:0] word_data;
    wire issue = busy && !ending && wait_clocks == 0;
    wire advance_word = issue && !phase_b && (&cursor[3:0]) && cursor != last_bit;
    wire arm = start && !busy && (|claim) && !stop;
    wire write_idle = data_write && !word_addr[8] && !busy && !arm;
    wire [7:0] addr = write_idle ? word_addr[7:0] : arm ? 8'd0 : cursor[11:4] + 1'b1;
    wire symbol = phase_b ? saved_bit : word_data[cursor[3:0]];
    wire [1:0] entry = {symbol, phase_b};
    wire [15:0] duration = durations[entry];
    wire [8:0] frac_sum = {1'b0,fraction} + {1'b0,duration[7:0]};

    RM_IHPSG13_1P_256x16_c2_bm_bist ram (
        .A_CLK(clk), .A_MEN(write_idle || arm || advance_word),
        .A_WEN(write_idle), .A_REN(!write_idle), .A_ADDR(addr), .A_DIN(wdata),
        .A_DLY(1'b1), .A_DOUT(word_data), .A_BM(16'hffff), .A_BIST_CLK(1'b0),
        .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
        .A_BIST_ADDR(8'd0), .A_BIST_DIN(16'd0), .A_BIST_BM(16'd0)
    );

    always @(posedge clk) begin
        if (rst) begin
            busy <= 0;
            claim <= 0;
            level <= 0;
            idle_level <= 0;
            two_phases <= 0;
            last_bit <= 0;
            levels <= 0;
            durations[0] <= 0; durations[1] <= 0;
            durations[2] <= 0; durations[3] <= 0;
        end else begin
            if (cfg_write && !busy) begin
                case (cfg_addr)
                    3'd0: begin
                        claim <= wdata[1:0];
                        idle_level <= wdata[3:2];
                        level <= wdata[3:2];
                        two_phases <= wdata[4];
                    end
                    3'd1: if (wdata[15:12] == 0) last_bit <= wdata[11:0];
                    3'd2: levels <= wdata[7:0];
                    3'd4, 3'd5, 3'd6, 3'd7: durations[cfg_addr[1:0]] <= wdata;
                    default: ;
                endcase
            end
            if (stop) begin
                busy <= 0;
                level <= idle_level;
            end else if (arm) begin
                busy <= 1;
                cursor <= 0;
                phase_b <= 0;
                ending <= 0;
                fraction <= 0;
                wait_clocks <= 0;
            end else if (busy) begin
                if (wait_clocks != 0)
                    wait_clocks <= wait_clocks - 1'b1;
                else if (ending) begin
                    busy <= 0;
                    level <= idle_level;
                end else begin
                    level <= levels[2*entry +: 2];
                    fraction <= frac_sum[7:0];
                    wait_clocks <= {1'b0,duration[15:8]} + {8'b0,frac_sum[8]};
                    if (!phase_b) begin
                        saved_bit <= symbol;
                        cursor <= cursor + 1'b1;
                        ending <= (cursor == last_bit) && !two_phases;
                    end else
                        ending <= cursor == last_bit + 12'd1;
                    phase_b <= !phase_b && two_phases;
                end
            end
        end
    end
endmodule
`default_nettype wire
