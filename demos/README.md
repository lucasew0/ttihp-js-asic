# Demos

**[Try the chip in your browser](https://lucasew0.github.io/ttihp-js-asic/try/)**: nothing to install, the page runs the chip's own Verilog.

Each runs from a clean checkout with one command and ends in a line that says PASS or FAIL and how many of how many. All of them run the chip's own
Verilog in simulation; nothing here has run on hardware yet.

    sudo apt install verilator sigrok-cli        # Verilator 5 or newer
    pip install -r demos/requirements.txt

| Demo | What happens | Result | Judge | Command | Time |
|---|---|---|---|---|---|
| [1. From a page of text to the wire](1-spec-to-wire/README.md) | An invented bus: the chip hears requests, keeps registers and answers by itself, after the host has let go | 4,000 of 4,000 exchanges; 14 of 14 planted mistakes noticed | a peer written from the page; a second judge by another AI session that saw only the page: 6,000 of 6,000, after it had found a mistake | `python demos/1-spec-to-wire/run.py` | 35 s |
| [2. Four protocols at once](2-four-at-once/README.md) | A sensor that answers, a UART, LEDs and SPI in both directions, one on each engine | 40 of 40 rounds right; 0 of 497,873 edges move against each one alone | sigrok, and the peer of demo 1 | `python demos/2-four-at-once/run.py` | 50 s |
| [3. A device that brings its own driver](3-own-driver/README.md) | An unknown device sends the program for its own protocol, and the chip speaks it. Pick the seed yourself | 96 of 96; 318 of 320 in a larger run | a judge that knows only the protocol | `python demos/3-own-driver/run.py --seed yourname` | 20 s |
| [4. Any cable will do](4-any-cable/README.md) | Two chips keep talking while wires are swapped, shorted, cut and pulled, and find each other again when one loses its power | 40 of 40 cables | word for word at both ends | `python demos/4-any-cable/run.py` | 3 min |
| [5. Not today](5-not-today/README.md) | A sensor dies while it is read. The chip brings it back and the program never notices | 0 of 84 failures noticed; 84 of 84 without the chip | a sensor model that never fails | `python demos/5-not-today/run.py` | 40 s |
| [6. The chip in your browser](6-in-your-browser/README.md) | A page that runs the chip's Verilog: invent a protocol, change the chip's program, cut the cable between two chips | every edge as in the native simulation, 32 of 32 devices | the page is compared with the originals | [open it](https://lucasew0.github.io/ttihp-js-asic/try/) | at once |

Times are from a computer with 4 cores, the first run also compiles the chip. `python demos/all.py` runs them all and ends in one line.

Two more are ready for a Terasic DE10-Lite FPGA board, tilt and a counter that checks some 10,000 answers a second: [fpga/de10_lite](../fpga/de10_lite/README.md).
They pass in simulation and have not run on a board yet.
