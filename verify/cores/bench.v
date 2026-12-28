// The chip wired to protocol cores that other people wrote. One module per protocol; the protocol
// wires also leave on `wire_*` ports for the sigrok decoders. Bidirectional pins are pulled up.
`default_nettype none
`define CHIP(SRC) \
  wire [7:0] uio_out, uio_oe; \
  wire [7:0] uio = (uio_out | ~uio_oe) & ~outside_low; \
  tt_um_lucasew0_braavos chip (.ui_in({ui_in[7:5], SRC}), .uo_out(uo_out), .uio_in(uio), .uio_out(uio_out), \
                               .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));

// verilog-uart (Alex Forencich) <-> chip: uo[0] is TXD, ui[0] is RXD
module bench_uart (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [15:0] prescale, input wire [7:0] tx_data, input wire tx_valid, output wire tx_ready,
    output wire [7:0] rx_data, output wire rx_valid, output wire frame_error,
    output wire wire_tx, output wire wire_rx
);
  wire [7:0] outside_low = 8'd0;
  assign wire_tx = uo_out[0];
  `CHIP({4'd0, wire_rx})
  uart core (.clk(clk), .rst(~rst_n), .s_axis_tdata(tx_data), .s_axis_tvalid(tx_valid), .s_axis_tready(tx_ready),
             .m_axis_tdata(rx_data), .m_axis_tvalid(rx_valid), .m_axis_tready(1'b1), .rxd(wire_tx), .txd(wire_rx),
             .tx_busy(), .rx_busy(), .rx_overrun_error(), .rx_frame_error(frame_error), .prescale(prescale));
endmodule

// verilog_spi (Jan Schiefer) as target <- chip as controller: uo[1] SCK, uo[2] MOSI, uo[3] CS, ui[0] MISO
module bench_spi_slave (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] tx_data, output wire [7:0] rx_data, output wire busy,
    output wire wire_clk, output wire wire_mosi, output wire wire_miso, output wire wire_cs
);
  wire [7:0] outside_low = 8'd0;
  assign {wire_cs, wire_mosi, wire_clk} = uo_out[3:1];
  `CHIP({4'd0, wire_miso})
  spi_module #(.SPI_MASTER(1'b0)) core (.master_clock(clk), .SCLK_OUT(), .SCLK_IN(wire_clk), .SS_OUT(), .SS_IN(wire_cs),
      .OUTPUT_SIGNAL(wire_miso), .processing_word(busy), .process_next_word(1'b1), .data_word_send(tx_data),
      .INPUT_SIGNAL(wire_mosi), .data_word_recv(rx_data), .do_reset(~rst_n), .is_ready());
endmodule

// SPI_Master (nandland) -> chip as target: ui[0] SCK, ui[1] MOSI, ui[2] CS, uo[0] MISO
module bench_spi_master (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [3:0] tx_count, input wire [7:0] tx_data, input wire tx_valid, output wire tx_ready,
    output wire [7:0] rx_data, output wire rx_valid,
    output wire wire_clk, output wire wire_mosi, output wire wire_miso, output wire wire_cs
);
  wire [7:0] outside_low = 8'd0;
  assign wire_miso = uo_out[0];
  `CHIP(({2'd0, wire_cs, wire_mosi, wire_clk}))
  SPI_Master_With_Single_CS #(.SPI_MODE(0), .CLKS_PER_HALF_BIT(15), .MAX_BYTES_PER_CS(8), .CS_INACTIVE_CLKS(40)) core (
      .i_Rst_L(rst_n), .i_Clk(clk), .i_TX_Count(tx_count), .i_TX_Byte(tx_data), .i_TX_DV(tx_valid), .o_TX_Ready(tx_ready),
      .o_RX_Count(), .o_RX_DV(rx_valid), .o_RX_Byte(rx_data), .o_SPI_Clk(wire_clk), .i_SPI_MISO(wire_miso),
      .o_SPI_MOSI(wire_mosi), .o_SPI_CS_n(wire_cs));
endmodule
// Mode 3 at 5 MHz, the most that an ADXL345 takes
module bench_spi_fast (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [4:0] tx_count, input wire [7:0] tx_data, input wire tx_valid, output wire tx_ready,
    output wire [7:0] rx_data, output wire rx_valid,
    output wire wire_clk, output wire wire_mosi, output wire wire_miso, output wire wire_cs
);
  wire [7:0] outside_low = 8'd0;
  assign wire_miso = uo_out[0];
  `CHIP(({2'd0, wire_cs, wire_mosi, wire_clk}))
  SPI_Master_With_Single_CS #(.SPI_MODE(3), .CLKS_PER_HALF_BIT(6), .MAX_BYTES_PER_CS(16), .CS_INACTIVE_CLKS(60)) core (
      .i_Rst_L(rst_n), .i_Clk(clk), .i_TX_Count(tx_count), .i_TX_Byte(tx_data), .i_TX_DV(tx_valid), .o_TX_Ready(tx_ready),
      .o_RX_Count(), .o_RX_DV(rx_valid), .o_RX_Byte(rx_data), .o_SPI_Clk(wire_clk), .i_SPI_MISO(wire_miso),
      .o_SPI_MOSI(wire_mosi), .o_SPI_CS_n(wire_cs));
endmodule

// verilog-i2c (Alex Forencich): its controller and its target on one bus with the chip, uio[0] SDA, uio[1] SCL
module bench_i2c (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [6:0] cmd_address, input wire cmd_start, input wire cmd_read, input wire cmd_write, input wire cmd_stop,
    input wire cmd_valid, output wire cmd_ready, input wire [7:0] m_tx_data, input wire m_tx_valid, output wire m_tx_ready,
    output wire [7:0] m_rx_data, output wire m_rx_valid, output wire m_busy, output wire missed_ack,
    input wire [15:0] prescale,
    input wire [6:0] target_address, input wire target_on, input wire [7:0] t_tx_data, input wire t_tx_valid,
    output wire t_tx_ready, output wire [7:0] t_rx_data, output wire t_rx_valid,
    output wire wire_sda, output wire wire_scl
);
  wire m_scl, m_sda, t_scl, t_sda;                  // 0 pulls low
  wire [7:0] outside_low = {6'd0, ~(m_scl & t_scl), ~(m_sda & t_sda)};
  `CHIP(5'd0)
  assign {wire_scl, wire_sda} = uio[1:0];
  i2c_master controller (.clk(clk), .rst(~rst_n), .s_axis_cmd_address(cmd_address), .s_axis_cmd_start(cmd_start),
      .s_axis_cmd_read(cmd_read), .s_axis_cmd_write(cmd_write), .s_axis_cmd_write_multiple(1'b0), .s_axis_cmd_stop(cmd_stop),
      .s_axis_cmd_valid(cmd_valid), .s_axis_cmd_ready(cmd_ready), .s_axis_data_tdata(m_tx_data), .s_axis_data_tvalid(m_tx_valid),
      .s_axis_data_tready(m_tx_ready), .s_axis_data_tlast(1'b1), .m_axis_data_tdata(m_rx_data), .m_axis_data_tvalid(m_rx_valid),
      .m_axis_data_tready(1'b1), .m_axis_data_tlast(), .scl_i(wire_scl), .scl_o(m_scl), .scl_t(), .sda_i(wire_sda),
      .sda_o(m_sda), .sda_t(), .busy(m_busy), .bus_control(), .bus_active(), .missed_ack(missed_ack), .prescale(prescale),
      .stop_on_idle(1'b0));
  i2c_slave target (.clk(clk), .rst(~rst_n), .release_bus(1'b0), .s_axis_data_tdata(t_tx_data), .s_axis_data_tvalid(t_tx_valid),
      .s_axis_data_tready(t_tx_ready), .s_axis_data_tlast(1'b0), .m_axis_data_tdata(t_rx_data), .m_axis_data_tvalid(t_rx_valid),
      .m_axis_data_tready(1'b1), .m_axis_data_tlast(), .scl_i(wire_scl), .scl_o(t_scl), .scl_t(), .sda_i(wire_sda),
      .sda_o(t_sda), .sda_t(), .busy(), .bus_address(), .bus_addressed(), .bus_active(), .enable(target_on),
      .device_address(target_address), .device_address_mask(7'h7F));
endmodule

// FPGA-CAN (WangXuan95) and the chip as the two nodes of a 500 kbit/s bus: ui[0] RXD, uo[0] & uo[1] TXD
module bench_can (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [31:0] tx_data, input wire tx_valid, output wire tx_ready,
    output wire [7:0] rx_data, output wire rx_valid, output wire rx_last, output wire [28:0] rx_id, output wire rx_ide,
    input wire disturb, output wire wire_can, output wire chip_txd, output wire core_txd
);
  wire [7:0] outside_low = 8'd0;
  assign chip_txd = &uo_out[1:0], wire_can = chip_txd & core_txd & ~disturb;
  `CHIP({4'd0, wire_can})
  can_top #(.LOCAL_ID(11'h456), .RX_ID_SHORT_FILTER(11'd0), .RX_ID_SHORT_MASK(11'd0), .RX_ID_LONG_FILTER(29'd0),
            .RX_ID_LONG_MASK(29'd0), .default_c_PTS(16'd74), .default_c_PBS1(16'd15), .default_c_PBS2(16'd30)) core (
      .rstn(rst_n), .clk(clk), .can_rx(wire_can), .can_tx(core_txd), .tx_valid(tx_valid), .tx_ready(tx_ready), .tx_data(tx_data),
      .rx_valid(rx_valid), .rx_last(rx_last), .rx_data(rx_data), .rx_id(rx_id), .rx_ide(rx_ide));
endmodule

// usb_hid_host (nand2mario), a low-speed USB host at 12 MHz, and the chip as the device behind a transceiver
module bench_usb (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    output wire connected, output wire [1:0] device_type, output wire error, output wire both_drive,
    output wire wire_dp, output wire wire_dm
);
  reg [2:0] div = 0;
  always @(posedge clk) div <= (div == 3'd4) ? 3'd0 : div + 3'd1;
  wire usbclk = div[1];
  wire host_dp, host_dm, host_on, chip_on = uo_out[2];
  assign both_drive = host_on & chip_on;
  assign wire_dp = host_on ? host_dp : chip_on ? uo_out[1] : 1'b0;      // idle: the device pulls D- up
  assign wire_dm = host_on ? host_dm : chip_on ? uo_out[0] : 1'b1;
  wire [7:0] outside_low = 8'd0;
  `CHIP(({3'd0, wire_dp, wire_dm}))
  usb_hid_host_min #(.ROM_HEX(`USB_ROM)) core (.usbclk(usbclk), .usbrst_n(rst_n), .usb_dp_i(wire_dp), .usb_dm_i(wire_dm),
      .usb_dp_o(host_dp), .usb_dm_o(host_dm), .usb_oe(host_on), .connected(connected), .typ(device_type), .report(),
      .conerr(error), .key_modifiers(), .key1(), .key2(), .key3(), .key4(), .mouse_btn(), .mouse_dx(), .mouse_dy(),
      .game_l(), .game_r(), .game_u(), .game_d(), .game_a(), .game_b(), .game_x(), .game_y(), .game_sel(), .game_sta(),
      .dbg_hid_report());
endmodule

// JTAG TAP (Igor Mohor, OpenCores) <- chip as probe: uo[1] TCK, uo[2] TMS, uo[3] TDI, ui[3] TDO
module bench_jtag (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out,
    output wire extest, output wire wire_tck, output wire wire_tms, output wire wire_tdi, output wire wire_tdo
);
  wire tdo, tdo_on;
  wire [7:0] outside_low = 8'd0;
  assign {wire_tdi, wire_tms, wire_tck} = uo_out[3:1], wire_tdo = tdo | ~tdo_on;
  `CHIP(({1'b0, wire_tdo, 3'd0}))
  tap_top core (.tms_pad_i(wire_tms), .tck_pad_i(wire_tck), .trst_pad_i(~rst_n), .tdi_pad_i(wire_tdi), .tdo_pad_o(tdo),
      .tdo_padoe_o(tdo_on), .shift_dr_o(), .pause_dr_o(), .update_dr_o(), .capture_dr_o(), .extest_select_o(extest),
      .sample_preload_select_o(), .mbist_select_o(), .debug_select_o(), .tdo_o(), .debug_tdi_i(1'b0), .bs_chain_tdi_i(1'b0),
      .mbist_tdi_i(1'b0));
endmodule

// OpenDAP SW-DP (Luke Wren) <- chip as probe: uo[0] SWCLK, uio[SWDIO] SWDIO
module bench_swd (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out, input wire [2:0] pin,
    output wire power_request, output reg [31:0] ap_written, output reg [13:0] ap_where,
    output wire wire_swclk, output wire wire_swdio
);
  wire swdo, swdo_on, wen;
  wire [31:0] wdata;
  wire [7:0] sel;
  wire [5:0] addr;
  wire [7:0] outside_low = {7'd0, swdo_on & ~swdo} << pin;
  `CHIP(5'd0)
  assign wire_swclk = uo_out[0], wire_swdio = uio[pin];
  opendap_sw_dp #(.DPIDR(32'h0BC12477)) core (.swclk(wire_swclk), .rst_n(rst_n), .swdi(wire_swdio), .swdo(swdo), .swdo_en(swdo_on),
      .cdbgpwrupreq(power_request), .cdbgpwrupack(power_request), .csyspwrupreq(), .csyspwrupack(1'b1), .cdbgrstreq(),
      .cdbgrstack(1'b0), .instid(4'd0), .eventstat(1'b0), .ap_sel(sel), .ap_addr(addr), .ap_wdata(wdata), .ap_wen(wen), .ap_ren(),
      .ap_abort(), .ap_rdata({sel, 18'h2BEEF, addr}), .ap_rdy(1'b1), .ap_err(1'b0));
  always @(posedge wire_swclk) if (wen) begin ap_written <= wdata; ap_where <= {sel, addr}; end
endmodule

// PS/2 host (John Clayton, OpenCores) and the chip as the keyboard: open-drain uio pins
module bench_ps2 (
    input wire clk, input wire rst_n, input wire [7:0] ui_in, output wire [7:0] uo_out, input wire [2:0] clk_pin, input wire [2:0] data_pin,
    output wire [7:0] scan_code, output wire [7:0] ascii, output wire released, output wire ready, input wire taken,
    input wire [7:0] tx_data, input wire tx_write, output wire tx_ack, output wire tx_error, output wire wire_clk, output wire wire_data
);
  tri1 c, d;
  wire [7:0] outside_low = ({7'd0, ~c} << clk_pin) | ({7'd0, ~d} << data_pin);
  `CHIP(5'd0)
  assign c = (uio_oe[clk_pin] & ~uio_out[clk_pin]) ? 1'b0 : 1'bz;
  assign d = (uio_oe[data_pin] & ~uio_out[data_pin]) ? 1'b0 : 1'bz;
  assign wire_clk = c, wire_data = d;
  ps2_keyboard_interface #(.TIMER_60USEC_VALUE_PP(3600), .TIMER_60USEC_BITS_PP(12), .TIMER_5USEC_VALUE_PP(300), .TIMER_5USEC_BITS_PP(9)) core (
      .clk(clk), .reset(~rst_n), .ps2_clk(c), .ps2_data(d), .rx_extended(), .rx_released(released), .rx_shift_key_on(),
      .rx_scan_code(scan_code), .rx_ascii(ascii), .rx_data_ready(ready), .rx_read(taken), .tx_data(tx_data), .tx_write(tx_write),
      .tx_write_ack_o(tx_ack), .tx_error_no_keyboard_ack(tx_error));
endmodule
