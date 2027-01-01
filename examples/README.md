<!-- Written by examples/make.py. Change that file, not this one. -->
# Example programs, one folder for each protocol and role

| Folder | The chip is | Tried at | Instructions of the bit-engines | of the byte-engine | Test | Judge that we did not write |
|---|---|---|---|---|---|---|
| [`uart`](uart) | UART, sending on one engine and receiving on another | 115.4 kbaud to 3.75 Mbaud, 8 data bits | 11 |  | [test_uart_loopback](../test/test.py) | [verilog-uart](https://github.com/alexforencich/verilog-uart), sigrok |
| [`spi-controller`](spi-controller) | SPI controller | mode 0, 3.75 MHz | 9 |  | [test_spi_controller_mode0](../test/test.py) | [verilog_spi](https://github.com/janschiefer/verilog_spi), sigrok |
| [`spi-target`](spi-target) | SPI target | mode 0, 2 MHz | 5 |  | [test_spi_target](../verify/cores/test_cores.py) | [spi-master](https://github.com/nandland/spi-master), sigrok |
| [`i2c-controller`](i2c-controller) | I2C controller that waits for a target which stretches the clock | about 370 kHz | 17 |  | [test_i2c_controller](../verify/cores/test_cores.py) | [verilog-i2c](https://github.com/alexforencich/verilog-i2c), sigrok |
| [`i2c-target`](i2c-target) | I2C target that acknowledges its own address and no other | about 400 kHz | 23 |  | [test_i2c_target_reflex_ack](../test/test.py) | [verilog-i2c](https://github.com/alexforencich/verilog-i2c), sigrok |
| [`usb-sniffer`](usb-sniffer) | Low-speed USB: writes down every packet | 1.5 Mbit/s, sender up to 1.5 % off | 15 | 18 | [test_usb_listen](../test/test_usb_ls.py) |  |
| [`usb-mouse`](usb-mouse) | Low-speed USB: a mouse that a host enumerates | 1.5 Mbit/s | 23 | 235 | [test_usb_device_enumerates](../test/test_usb_ls.py) | [usb_hid_host](https://github.com/nand2mario/usb_hid_host), sigrok |
| [`ethernet-sniffer`](ethernet-sniffer) | 10BASE-T: writes down whole frames | 10 Mbit/s, edges up to 8 ns early or late | 3 | 28 | [test_eth_listen](../test/test_eth10.py) |  |
| [`ethernet-sender`](ethernet-sender) | 10BASE-T: sends frames from its memory | 10 Mbit/s | 4 | 17 | [test_eth_send](../test/test_eth10.py) |  |
| [`ethernet-arp`](ethernet-arp) | 10BASE-T: a station that answers ARP requests for its address | 10 Mbit/s | 7 | 143 | [test_eth_arp_station](../test/test_eth10.py) |  |
| [`can-sniffer`](can-sniffer) | CAN 2.0: writes down every bit of every frame | 500 kbit/s and 1 Mbit/s | 12 | 23 | [test_can_listen](../test/test_can.py) |  |
| [`can-sender`](can-sender) | CAN 2.0: sends frames, and backs off when another node wins | 500 kbit/s and 1 Mbit/s | 13 |  | [test_can_send](../test/test_can.py) | sigrok |
| [`can-node`](can-node) | CAN 2.0: a car's engine controller that acknowledges and answers | 500 kbit/s and 1 Mbit/s | 31 | 142 | [test_can_node_emulates_an_ecu](../test/test_can.py) | [FPGA-CAN](https://github.com/WangXuan95/FPGA-CAN) at 500 kbit/s, sigrok |
| [`jtag-sniffer`](jtag-sniffer) | JTAG: writes down every clock | 1 and 5 MHz | 4 | 7 | [test_jtag_listen](../test/test_jtag.py) |  |
| [`jtag-target`](jtag-target) | JTAG target: IDCODE, BYPASS and a register of its own | 200 kHz; 500 also passed, 600 failed | 6 | 90 | [test_jtag_target](../test/test_jtag.py) | sigrok |
| [`jtag-probe`](jtag-probe) | JTAG probe | 1 and 3 MHz | 7 | 25 | [test_jtag_probe](../test/test_jtag.py) | [OpenCores TAP](https://github.com/freecores/jtag), sigrok |
| [`swd-sniffer`](swd-sniffer) | Serial Wire Debug: writes down every clock | 1 and 5 MHz | 11 | 7 | [test_swd_listen](../test/test_swd.py) |  |
| [`swd-target`](swd-target) | SWD target: a debug port that a probe identifies and powers up | 400 kHz; 700 also passed, 850 failed | 18 | 146 | [test_swd_target](../test/test_swd.py) | sigrok |
| [`swd-probe`](swd-probe) | SWD probe | 1 and 5 MHz | 6 | 25 | [test_swd_probe](../test/test_swd.py) | [OpenDAP](https://github.com/Wren6991/OpenDAP), sigrok |
| [`ps2-sniffer`](ps2-sniffer) | PS/2: writes down both directions | 10 to 16.7 kHz | 15 |  | [test_ps2_listen](../test/test_ps2.py) |  |
| [`ps2-keyboard`](ps2-keyboard) | PS/2 keyboard with its commands | 10 to 16.7 kHz | 31 | 154 | [test_ps2_keyboard](../test/test_ps2.py) | [OpenCores ps2](https://github.com/freecores/ps2) |
| [`ps2-host`](ps2-host) | PS/2 host: takes keys, sends commands | 10 to 16.7 kHz | 24 |  | [test_ps2_host](../test/test_ps2.py) |  |

Where the last column is empty, the judge is our own model of the protocol in [`test/protocols`](../test/protocols), written from the standard and
checked against published packets, zlib and sigrok. All of it ran in simulation, not on hardware.

Each folder holds

- `engineN.bit`: the program of a bit-engine, with its settings,
- `program.byte`: the program of the byte-engine, if the role needs one,
- `load.txt`: everything the host writes over SPI before the chip runs, one write per line, tables and settings included.

Assemble one, or change it first:

    cd sw
    python -m braavos ../examples/uart/engine0.bit           # a listing
    python -m braavos ../examples/uart/engine0.bit --c       # a C array for the host's firmware

The programs are taken out of the tests by `python examples/make.py`, so what stands here is what was tested; `--check` says whether that still holds.
45 more protocols are in [`verify/heldout`](../verify/heldout), and a whole exchange from specification to checked wave in
[`demos/1-spec-to-wire`](../demos/1-spec-to-wire).
