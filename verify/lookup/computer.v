// SPDX-License-Identifier: Apache-2.0
// A small RISC-V computer around PicoRV32's own SoC: 1 KB of RAM, a serial port, and no program of its own.
`default_nettype none
module computer (
    input  wire clk, resetn,
    output wire tx,
    output wire csn, sck, mosi,
    input  wire miso
);
  picosoc #(.MEM_WORDS(256), .STACKADDR(1024), .PROGADDR_RESET(32'h0010_0000)) soc (
      .clk(clk), .resetn(resetn), .iomem_ready(1'b0), .iomem_rdata(32'd0), .irq_5(1'b0), .irq_6(1'b0), .irq_7(1'b0),
      .ser_tx(tx), .ser_rx(1'b1), .flash_csb(csn), .flash_clk(sck), .flash_io0_do(mosi),
      .flash_io0_di(1'b0), .flash_io1_di(miso), .flash_io2_di(1'b0), .flash_io3_di(1'b0));
endmodule
