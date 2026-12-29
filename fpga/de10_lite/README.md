# BRAAVOS on the DE10-Lite

Tilt the board: BRAAVOS reads the accelerometer that is already on it and a dot rolls along the red LEDs.

The chip does the protocol work itself. A bit-engine makes the SPI mode 3 waveform and the 16-bit byte-engine runs the
sensor. A small loader in the FPGA stands in for the microcontroller that loads programs and shows the results.

1. Install Quartus Prime Lite with MAX 10 support, open `braavos.qpf` and press Compile.
2. Tools > Programmer: choose the USB-Blaster, add `output_files/braavos.sof`, press Start.
3. HEX5-4 show `E5`, the sensor's ID. HEX2-0 show the X reading in hexadecimal (100 = 1 g), HEX3 its sign.

| Control | What it does |
|---|---|
| KEY0 | reset |
| KEY1 | hold it: the dot follows Y instead of X |
| SW9 | down for this demo. Up: an outside host drives the chip's SPI port on GPIO 8 (SCK), 9 (CS), 10 (MOSI), 11 (MISO) |

GPIO 0-7 are the chip's eight two-way pins (3.3 V only), GPIO 12-15 are uo[0], uo[4], uo[5] and host IRQ.

The chip runs at 25 MHz here, so that any timing worry is out of the way; protocol dividers are set for that clock.
The program store and the SRAM are FPGA versions (`fpga_cells.v`); everything else is the same Verilog as the chip.
`python build.py` writes `boot.hex` again after a change to the programs in it.

Checked:

- the whole design in simulation with a model of the sensor: `sh verify/cores/fetch.sh`, then `python -m pytest cores/test_board.py` in `verify/`
- the size, with Yosys' synthesis for this family: about 17,000 logic cells and 5,400 flops for the chip, of the 49,760 on the board, and one memory block

Not checked yet: Quartus itself and a real board. The pin numbers agree between two public DE10-Lite projects.
