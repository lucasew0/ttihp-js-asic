# Every protocol that the chip has spoken

All of it is firmware: the Verilog did not change for any of them. All of it ran in simulation, not on hardware. Speeds are for the chip's 60 MHz clock.

- [22 roles on 9 well-known buses](#well-known-buses): we chose them, so the chip was partly made for them.
- [45 protocols that we did not choose](#45-protocols-that-we-did-not-choose): the honest test of "not designed for".
- [Protocols that did not exist](#protocols-that-did-not-exist): invented by a random generator or on paper.
- [Longer jobs](#longer-jobs): a memory, a sensor, a crowd of devices.

## Well-known buses

"Words" is the size of the program: instructions of the bit-engines + words of the byte-engine. "Our model" is written from the standard and checked against
published packets, zlib and sigrok; the other judges are other people's work.

| Program | The chip is | Tried at | Words | Test | Judge |
|---|---|---|---|---|---|
| [`uart`](../examples/uart) | UART, sending on one engine and receiving on another | 115.4 kbaud to 3.75 Mbaud, 8 data bits | 11 + 0 | [test_uart_loopback](../test/test.py) | [verilog-uart](https://github.com/alexforencich/verilog-uart), sigrok |
| [`spi-controller`](../examples/spi-controller) | SPI controller | mode 0, 3.75 MHz | 9 + 0 | [test_spi_controller_mode0](../test/test.py) | [verilog_spi](https://github.com/janschiefer/verilog_spi), sigrok |
| [`spi-target`](../examples/spi-target) | SPI target | mode 0, 2 MHz | 5 + 0 | [test_spi_target](../verify/cores/test_cores.py) | [spi-master](https://github.com/nandland/spi-master), sigrok |
| [`i2c-controller`](../examples/i2c-controller) | I2C controller that waits for a target which stretches the clock | about 370 kHz | 17 + 0 | [test_i2c_controller](../verify/cores/test_cores.py) | [verilog-i2c](https://github.com/alexforencich/verilog-i2c), sigrok |
| [`i2c-target`](../examples/i2c-target) | I2C target that acknowledges its own address and no other | about 400 kHz | 23 + 0 | [test_i2c_target_reflex_ack](../test/test.py) | [verilog-i2c](https://github.com/alexforencich/verilog-i2c), sigrok |
| [`usb-sniffer`](../examples/usb-sniffer) | Low-speed USB: writes down every packet | 1.5 Mbit/s, sender up to 1.5 % off | 15 + 18 | [test_usb_listen](../test/test_usb_ls.py) | our model |
| [`usb-mouse`](../examples/usb-mouse) | Low-speed USB: a mouse that a host enumerates | 1.5 Mbit/s | 23 + 234 | [test_usb_device_enumerates](../test/test_usb_ls.py) | [usb_hid_host](https://github.com/nand2mario/usb_hid_host), sigrok |
| [`ethernet-sniffer`](../examples/ethernet-sniffer) | 10BASE-T: writes down whole frames | 10 Mbit/s, edges up to 8 ns early or late | 3 + 28 | [test_eth_listen](../test/test_eth10.py) | our model |
| [`ethernet-sender`](../examples/ethernet-sender) | 10BASE-T: sends frames from its memory | 10 Mbit/s | 4 + 17 | [test_eth_send](../test/test_eth10.py) | our model |
| [`ethernet-arp`](../examples/ethernet-arp) | 10BASE-T: a station that answers ARP requests for its address | 10 Mbit/s | 7 + 143 | [test_eth_arp_station](../test/test_eth10.py) | our model |
| [`can-sniffer`](../examples/can-sniffer) | CAN 2.0: writes down every bit of every frame | 500 kbit/s and 1 Mbit/s | 12 + 23 | [test_can_listen](../test/test_can.py) | our model |
| [`can-sender`](../examples/can-sender) | CAN 2.0: sends frames, and backs off when another node wins | 500 kbit/s and 1 Mbit/s | 13 + 0 | [test_can_send](../test/test_can.py) | sigrok |
| [`can-node`](../examples/can-node) | CAN 2.0: a car's engine controller that acknowledges and answers | 500 kbit/s and 1 Mbit/s | 31 + 142 | [test_can_node_emulates_an_ecu](../test/test_can.py) | [FPGA-CAN](https://github.com/WangXuan95/FPGA-CAN) at 500 kbit/s, sigrok |
| [`jtag-sniffer`](../examples/jtag-sniffer) | JTAG: writes down every clock | 1 and 5 MHz | 4 + 7 | [test_jtag_listen](../test/test_jtag.py) | our model |
| [`jtag-target`](../examples/jtag-target) | JTAG target: IDCODE, BYPASS and a register of its own | 200 kHz; 500 also passed, 600 failed | 6 + 90 | [test_jtag_target](../test/test_jtag.py) | sigrok |
| [`jtag-probe`](../examples/jtag-probe) | JTAG probe | 1 and 3 MHz | 7 + 25 | [test_jtag_probe](../test/test_jtag.py) | [OpenCores TAP](https://github.com/freecores/jtag), sigrok |
| [`swd-sniffer`](../examples/swd-sniffer) | Serial Wire Debug: writes down every clock | 1 and 5 MHz | 11 + 7 | [test_swd_listen](../test/test_swd.py) | our model |
| [`swd-target`](../examples/swd-target) | SWD target: a debug port that a probe identifies and powers up | 400 kHz; 700 also passed, 850 failed | 18 + 146 | [test_swd_target](../test/test_swd.py) | sigrok |
| [`swd-probe`](../examples/swd-probe) | SWD probe | 1 and 5 MHz | 6 + 25 | [test_swd_probe](../test/test_swd.py) | [OpenDAP](https://github.com/Wren6991/OpenDAP), sigrok |
| [`ps2-sniffer`](../examples/ps2-sniffer) | PS/2: writes down both directions | 10 to 16.7 kHz | 15 + 0 | [test_ps2_listen](../test/test_ps2.py) | our model |
| [`ps2-keyboard`](../examples/ps2-keyboard) | PS/2 keyboard with its commands | 10 to 16.7 kHz | 31 + 149 | [test_ps2_keyboard](../test/test_ps2.py) | [OpenCores ps2](https://github.com/freecores/ps2) |
| [`ps2-host`](../examples/ps2-host) | PS/2 host: takes keys, sends commands | 10 to 16.7 kHz | 24 + 0 | [test_ps2_host](../test/test_ps2.py) | our model |

Not at the limit of the standard: 10BASE-T is received with edges up to 8 ns early or late, where the standard allows 13.5 ns. A JTAG or SWD *target* answers from the byte-engine,
which sets the clock it can follow; as listener or probe the chip has no such limit.

## 45 protocols that we did not choose

sigrok, an open logic analyser, has decoders for about a hundred protocols. 45 of them read pins and were new to this chip,
and all 45 are here. The order was drawn from the hash of the chip's commit at the time, so the first ones were not the easy ones. For each one we wrote firmware, let the chip send, and gave the recorded wires to sigrok. "All 56 lines" means that sigrok printed exactly the 56 lines
that it should have, nothing missing and nothing extra. The bits and bytes are random.

**Who hears it?** In 16 of them one chip plays both ends, with one engine for each party, over real pins. In 17 the chip sends, and [a second chip](../verify/heldout/listen.py) listens to the recording that sigrok has read:
played at its own speed, slower, and faster, because no real sender has our clock. What it hears has to be, line for line, what sigrok said. We wrote the listeners with one set of random data and then ran them with a second one: 17 of 17 both times. A listener needs 2 to 16 instructions. The other 12 are only sent.

| Drawn | sigrok's name | What it is | The chip plays | Shortest pulse | Engines, instructions | Read back by sigrok |
|---|---|---|---|---|---|---|
| 1 | [`ieee488`](../verify/heldout/round1.py#L400) | IEEE-488: eight data lines and the three-wire handshake | both ends | 200 ns | 4, 48 | all 56 lines |
| 2 | [`cec`](../verify/heldout/round1.py#L160) | HDMI CEC: a television and a player, with acknowledge | both ends | 600 us | 2, 48 | all 19 lines |
| 3 | [`dali`](../verify/heldout/round1.py#L123) | DALI: a controller and a lamp on one wire | both ends | 417 us | 2, 46 | all 21 lines |
| 4 | [`tlc5620`](../verify/heldout/round1.py#L27) | TLC5620: four digital-to-analogue converters | the sender; a second chip hears it | 500 ns | 1, 12 | all 68 lines |
| 5 | [`gpib`](../verify/heldout/round1.py#L389) | IEEE-488: eight data lines and the three-wire handshake | both ends | 200 ns | 4, 34 | all 70 lines |
| 6 | [`mcs48`](../verify/heldout/round1.py#L412) | MCS-48 program memory: address and data share eight lines | both ends | 400 ns | 4, 38 | all 100 lines |
| 7 | [`tdm_audio`](../verify/heldout/round1.py#L63) | TDM audio: eight channels of 16 bits at 48 kHz, from memory | the sender; a second chip hears it | 67 ns | 1, 14 | all 320 lines |
| 8 | [`swim`](../verify/heldout/round1.py#L566) | SWIM: an STM8 programmer and its target | both ends | 250 ns | 2, 58 | all 25 lines |
| 9 | [`wiegand`](../verify/heldout/round1.py#L94) | Wiegand: a card reader, 26 bits | the sender; a second chip hears it | 50 us | 1, 11 | all 4 lines |
| 10 | [`z80`](../verify/heldout/round1.py#L466) | Z80: every kind of bus cycle | the sender | 1.13 us | 4, 21 | all 80 lines |
| 11 | [`ook`](../verify/heldout/round1.py#L235) | On-off keying: an Oregon Scientific v3 weather sensor | the sender; a second chip hears it | 488 us | 1, 2 | all 192 lines |
| 12 | [`iec`](../verify/heldout/round1.py#L318) | Commodore's serial bus: a talker and a listener | both ends | 40 us | 2, 32 | all 40 lines |
| 13 | [`qi`](../verify/heldout/round2.py#L9) | Qi: what a phone tells the charger, 2 kbit/s | the sender; a second chip hears it | 250 us | 1, 6 | all 26 lines |
| 14 | [`dsi`](../verify/heldout/round2.py#L50) | DSI: light levels, and a dimmer that receives them | both ends | 833 us | 2, 18 | all 16 lines |
| 15 | [`graycode`](../verify/heldout/round2.py#L76) | Gray code: a rotary encoder with four tracks | the sender; a second chip hears it | 108 us | 1, 6 | all 126 lines |
| 16 | [`aud`](../verify/heldout/round2.py#L105) | AUD: a trace port that sends only the digits of an address that changed | the sender | 117 ns | 2, 9 | all 40 lines |
| 17 | [`dmx512`](../verify/heldout/round2.py#L139) | DMX512: a start code and 479 lamps at 250 kbit/s, from memory | the sender; a second chip hears it | 4 us | 1, 14 | all 961 lines |
| 18 | [`st7735`](../verify/heldout/round2.py#L169) | ST7735: commands and pixels for a small display, 10 MHz | the sender; a second chip hears it | 50 ns | 1, 11 | all 213 lines |
| 19 | [`morse`](../verify/heldout/round2.py#L199) | Morse code: words of letters and digits | the sender | 1 ms | 1, 19 | all 24 lines |
| 20 | [`miller`](../verify/heldout/round2.py#L240) | Modified Miller code: a reader talks to an ISO 14443 A card, 106 kbit/s | the sender | 2.35 us | 1, 22 | all 3 lines |
| 21 | [`em4100`](../verify/heldout/round2.py#L282) | EM4100: an RFID tag that repeats its number | the sender; a second chip hears it | 256 us | 1, 2 | all 6 lines |
| 22 | [`seven_segment`](../verify/heldout/round2.py#L313) | Seven-segment display: eight lines from two engines | the sender | 2 ms | 3, 16 | all 32 lines |
| 23 | [`stepper_motor`](../verify/heldout/round2.py#L347) | Stepper motor: step and direction, every step with its own delay | the sender; a second chip hears it | 4 us | 1, 13 | all 96 lines |
| 24 | [`ir_rc6`](../verify/heldout/round2.py#L387) | RC-6: an infrared remote, mode 0, without the carrier | the sender; a second chip hears it | 445 us | 1, 27 | all 24 lines |
| 25 | [`dcf77`](../verify/heldout/round3.py#L22) | DCF77: the German time signal, one bit a second | the sender | 100 us | 1, 12 | all 34 lines |
| 26 | [`microwire`](../verify/heldout/round3.py#L75) | Microwire: a serial EEPROM of the 93C46 kind, and its answers | both ends | 2 us | 2, 13 | all 294 lines |
| 27 | [`parallel`](../verify/heldout/round3.py#L113) | Parallel bus: eight data lines and a clock, two bytes to a word | the sender | 200 ns | 3, 15 | all 298 lines |
| 28 | [`em4305`](../verify/heldout/round3.py#L143) | EM4305: a reader writes an RFID tag by switching its 125 kHz field | the sender | 4 us | 1, 21 | all 77 lines |
| 29 | [`usb_power_delivery`](../verify/heldout/round3.py#L200) | USB Power Delivery: a charger and a phone agree on a voltage, 300 kbit/s | the sender; a second chip hears it | 1.67 us | 1, 11 | all 36 lines |
| 30 | [`signature`](../verify/heldout/round3.py#L244) | Signature analysis: the four digits that an HP 5004A shows for a test point | the sender | 100 ns | 1, 13 | all 6 lines |
| 31 | [`sdcard_sd`](../verify/heldout/round3.py#L284) | SD card: a host starts a card up, and the card answers on the same wire | both ends | 1.25 us | 2, 22 | all 80 lines |
| 32 | [`avr_pdi`](../verify/heldout/round3.py#L358) | AVR PDI: a programmer talks to an ATxmega, whose answers use the same wire | both ends | 500 ns | 2, 11 | all 33 lines |
| 33 | [`rc_encode`](../verify/heldout/round3.py#L410) | PT2262: the encoder in cheap radio remotes, with three kinds of digit | the sender; a second chip hears it | 350 us | 1, 12 | all 39 lines |
| 34 | [`ir_nec`](../verify/heldout/round3.py#L439) | NEC infrared remote, without the carrier | the sender; a second chip hears it | 562 us | 1, 23 | all 15 lines |
| 35 | [`mdio`](../verify/heldout/round3.py#L479) | MDIO: a network controller reads and writes a PHY's registers, 2.5 MHz | both ends | 200 ns | 2, 18 | all 64 lines |
| 36 | [`maple_bus`](../verify/heldout/round3.py#L525) | Maple bus: a Dreamcast and its controller, two lines that take turns as the clock | both ends | 283 ns | 1, 23 | all 187 lines |
| 37 | [`t55xx`](../verify/heldout/round4.py#L13) | T55xx: writing an RFID tag by switching its field off and on | the sender | 4 us | 1, 19 | all 14 lines |
| 38 | [`flexray`](../verify/heldout/round4.py#L65) | FlexRay: 10 Mbit/s between the control units of a car | the sender; a second chip hears it | 100 ns | 1, 19 | all 278 lines |
| 39 | [`sda2506`](../verify/heldout/round4.py#L98) | SDA 2506: the 1-Kbit memory of old television sets | both ends | 5 us | 2, 32 | all 29 lines |
| 40 | [`i2s`](../verify/heldout/round4.py#L162) | I2S: stereo sound, 48 kHz, 16 bits | the sender; a second chip hears it | 317 ns | 1, 20 | all 200 lines |
| 41 | [`lpc`](../verify/heldout/round4.py#L188) | LPC: how a PC reaches its firmware and its old ports | both ends | 167 ns | 3, 12 | all 118 lines |
| 42 | [`ir_rc5`](../verify/heldout/round4.py#L229) | RC-5: Philips remote controls | the sender; a second chip hears it | 889 us | 1, 17 | all 20 lines |
| 43 | [`pwm`](../verify/heldout/round4.py#L249) | PWM: a new pulse width in every period | the sender | 500 ns | 1, 14 | all 238 lines |
| 44 | [`am230x`](../verify/heldout/round4.py#L277) | AM2302: a thermometer and hygrometer on one wire | both ends | 30 us | 2, 30 | all 80 lines |
| 45 | [`ac97`](../verify/heldout/round4.py#L338) | AC'97: the sound chip of a PC | the sender | 33 ns | 2, 15 | all 291 lines |

**What is weak about it:**

- 12 of the 45 are only sent, and nobody but sigrok hears them.
- In the 17 with a second chip, the listener turns the wire into words in its memory. The test program, not the chip, writes them out in sigrok's language and checks the checksums that lie in software.
- `ieee488` and `gpib` are two decoders for one bus, so these are 45 decoders and 44 buses.
- LPC runs at 3 MHz, the standard has 33. The DCF77 time signal runs 1,000 times too fast, only to save simulation time. AC'97 has its real clock but not the codec's data line.
- The SWIM target and the MCS-48 memory follow a script and do not decode the commands themselves.
- A decoder checks what it checks. It says nothing about electrical levels, and a few of its own blind spots are listed in
  [`verify/heldout`](../verify/heldout/README.md).
- The AI that wrote the firmware also worked on the chip. A session that did not know the chip has [done it once](../examples/unseen/README.md), for another bus.

`python verify/heldout/table.py` runs all of them again and prints this table (3 minutes). `python verify/heldout/listen.py` does the same for the 17 listeners (about 10 minutes), and `--spoil` is their control.

**The control.** `cd verify && python heldout/run.py --spoil` (5 minutes) takes one pulse, picked at random, out of each recording before sigrok reads it. sigrok refused **42 of 45**. The three others show what a decoder
does not look at: in T55xx and EM4305 the pulse was one cycle of the 125 kHz carrier, of which a bit has many; in DALI it was the first half of a bit, and sigrok takes the value from the second half.

## Protocols that did not exist

| What | How many | Result | Command |
|---|---|---|---|
| The Loft bus: [one page of rules](../demos/1-spec-to-wire/SPEC.md), a sensor on it, a peer written from the page | 4,000 exchanges | 4,000 right, 14 of 14 planted mistakes noticed | `python demos/1-spec-to-wire/run.py` |
| Random protocols of eight families, four at once, pulses of 70 to 700 ns | 640 | 640 right | `python verify/four/run.py` |
| The same with pulses of 20 to 150 ns | 640 | 589 right; [what failed](../README.md#four-protocols-at-once) | `python verify/four/run.py --fast` |
| Devices that teach the chip their protocol with their first message, pulses of 40 ns to 4 us | 320 | 319 right, the same as when the host loads the program | `cd verify && python teach/study.py formats --count 320 --seed readme1` |
| The same with pulses of 20 to 150 ns | 320 | 288 right, 287 when the host loads the program | the same command |

The eight families: asynchronous words as in a UART, plain bits with a limit on equal ones in a row, Manchester, pulse width, pulse distance, clock and data on two wires,
clock and two data wires, and a question that wants its answer on the same wire. Each draws its own speed, word length, polarity, bit order and jitter.

## Longer jobs

| The chip is | Judge | Where |
|---|---|---|
| The flash memory from which a RISC-V processor starts and reads every instruction | the processor (PicoRV32) and its own flash controller, unchanged | [`verify/lookup`](../verify/lookup) |
| A device with 256 registers whose answer begins half a clock after the address | our model | [`verify/lookup`](../verify/lookup) |
| Up to 112 I2C devices at once, played by one program | a bus master that checks every time of the I2C standard | [`verify/crowd`](../verify/crowd) |
| One end of a cable whose wires are swapped, broken or pulled out while it talks | a second chip and a count of what arrives | [`verify/cable`](../verify/cable) |
| A LoRa sender near 900 MHz, from an ordinary pin | an independent LoRa receiver (gr-lora_sdr); simulation of the radio, too | [`verify/radio`](../verify/radio) |
| A receiver for a sensor on the DE10-Lite board, over SPI | a model of the sensor, sigrok | [`fpga/de10_lite`](../fpga/de10_lite) |
