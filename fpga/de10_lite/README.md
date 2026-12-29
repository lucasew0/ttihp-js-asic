# BRAAVOS on the DE10-Lite

Two demos in one project, nothing to wire. **[Step by step, from installing Quartus to the video](GUIDE.md)**

- **Tilt** (all switches down): BRAAVOS reads the accelerometer that is already on the board and a dot rolls along the red LEDs.
- **Counting** (SW8 up): BRAAVOS is the sensor on [the bus we made up](../../demos/1-spec-to-wire/SPEC.md). `loft_judge.v`, a circuit beside it, asks some
  10,000 times a second over one wire, also with damaged, cut off and foreign messages, checks every answer and the time of every edge, and the digits count.

The chip does the protocol work itself. A bit-engine makes the SPI mode 3 waveform and the 16-bit byte-engine runs the
sensor or the registers. A small loader in the FPGA stands in for the microcontroller that loads programs and shows the results.

1. Install Quartus Prime Lite with MAX 10 support, open `braavos.qpf` and press Compile.
2. Tools > Programmer: choose the USB-Blaster, add `output_files/braavos.sof`, press Start.
3. HEX5-4 show `E5`, the sensor's ID. HEX2-0 show the X reading in hexadecimal (100 = 1 g), HEX3 its sign.

| Control | What it does |
|---|---|
| KEY0 | reset |
| KEY1 | tilt: hold it and the dot follows Y instead of X. Counting: hold it to cut the wire |
| SW8 | up: the counting demo. HEX5-0 show the right exchanges in thousands, LEDR9 is on while none was wrong |
| SW0 | counting: up shows the wrong exchanges, one by one |
| SW9 | down for this demo. Up: an outside host drives the chip's SPI port on GPIO 8 (SCK), 9 (CS), 10 (MOSI), 11 (MISO) |

GPIO 0-7 are the chip's eight two-way pins (3.3 V only); while it counts, 0-2 show the wire, the judge's pull and the chip's pull instead. GPIO 12-15 are uo[0], uo[4], uo[5] and host IRQ.

The chip runs at 25 MHz here, so that any timing worry is out of the way; protocol dividers are set for that clock.
The program store and the SRAM are FPGA versions (`fpga_cells.v`); everything else is the same Verilog as the chip.
`python build.py` writes `boot.hex` again after a change to the programs in it.

Checked:

- the whole design in simulation, tilt with a model of the sensor, counting with ten planted mistakes in the chip's program, all noticed: `sh verify/cores/fetch.sh`, then `python -m pytest cores/test_board.py` in `verify/`
- the size of the whole project, with Yosys' synthesis for this family: about 19,300 logic cells and 5,900 flops, of the 49,760 on the board, and one memory block
- the speed, only as a hint, on another FPGA family (ECP5, nextpnr): the chip reaches 30 MHz of the 25 needed, the judge 70 of 50. Quartus' own timing report decides

Not checked yet: Quartus itself and a real board. The pin numbers agree between two public DE10-Lite projects.
