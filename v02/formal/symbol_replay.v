// SPDX-License-Identifier: Apache-2.0
// Model the two addressed SRAM words under synchronous, full-word operation.
module RM_IHPSG13_1P_512x16_c2_bm_bist(
    input A_CLK, A_MEN, A_WEN, A_REN, A_DLY, A_BIST_CLK, A_BIST_EN,
          A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
    input [8:0] A_ADDR, A_BIST_ADDR,
    input [15:0] A_DIN, A_BM, A_BIST_DIN, A_BIST_BM,
    output reg [15:0] A_DOUT
);
    reg [15:0] words [0:1];
    // The controller receives synchronous reset on the first edge. Its
    // pre-reset SRAM pins are unconstrained on that edge.
    reg after_reset = 0;
    always @(posedge A_CLK) after_reset <= 1;
    always @(posedge A_CLK) if (A_MEN) begin
        if (after_reset) assert(A_ADDR <= 1 && !A_BIST_EN);
        assert(A_REN != A_WEN);
        if (A_WEN) begin
            assert(&A_BM);
            words[A_ADDR[0]] <= A_DIN;
        end else
            A_DOUT <= words[A_ADDR[0]];
    end
endmodule

module symbol_replay(input clk);
    (* anyconst *) reg [16:0] payload;
    (* anyconst *) reg dual;
    (* anyseq *) reg [15:0] noise;
    reg [6:0] tick = 0;
    always @(posedge clk) tick <= tick + 1'b1;

    wire start = tick == 6 || tick == 44;
    wire busy;
    wire [1:0] claim, level;
    // Starting a busy bank, writing its SRAM or reconfiguring it must all
    // leave the stream intact. A different host command may arrive each tick.
    wire collide = tick >= 7 && busy && !start;
    wire load = tick == 1 || tick == 2;
    wire setup = tick >= 3 && tick <= 5;
    wire [15:0] value = tick == 1 ? payload[15:0] :
                        tick == 2 ? {15'd0,payload[16]} :
                        tick == 3 ? {11'd0,dual,4'b0011} :
                        tick == 4 ? 16'd16 :
                        tick == 5 ? 16'b00000000_00_11_10_01 : noise;
    braavos_symbol_bank dut(
        .clk(clk), .rst(tick == 0), .start(start || (collide && noise[1:0] == 0)),
        .stop(1'b0), .data_write(load || (collide && noise[1:0] == 1)),
        .cfg_write(setup || (collide && noise[1:0] == 2)),
        .word_addr(load ? {8'd0,tick == 2} : noise[10:2]),
        .cfg_addr(setup ? tick[2:0] - 3'd3 : noise[4:2]),
        .wdata(value), .busy(busy), .claim(claim), .level(level)
    );

    // Outputs are observed before the active edge, one edge after issue.
    wire [6:0] first = tick >= 44 ? 7'd46 : 7'd8;
    wire [6:0] offset = tick - first;
    wire visible = tick >= first && offset < (dual ? 34 : 17);
    wire [4:0] bit_index = dual ? offset[5:1] : offset[4:0];
    wire bit_value = payload[bit_index];
    wire second_phase = dual && offset[0];
    wire [1:0] expected = second_phase ? (bit_value ? 0 : 2) : (bit_value ? 3 : 1);
    always @(posedge clk) if (tick >= 7) begin
        assert(claim == 3);
        assert(busy == (visible || tick == 7 || tick == 45));
        if (visible) assert(level == expected);
        else assert(level == 0);
    end
endmodule
