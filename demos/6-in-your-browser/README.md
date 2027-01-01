# The chip in your browser

**[Open the page](https://lucasew0.github.io/ttihp-js-asic/try/)**, or download [`index.html`](index.html) and open that. It is one file of 0.9 MB, needs no installation and no server, and runs the chip's own Verilog, clock by clock.

![The page: a protocol made up by the visitor, the program that the device sends, and the chip's answer](page.png)

- **Invent a protocol.** Pick the kind, the speed, the word length, or let chance pick. The device sends the chip its program, and then the two talk. Damage the program or leave it out, and see
  that the talk fails.
- **Change its program.** The two programs of [demo 1](../1-spec-to-wire/README.md), ready to be edited. Ask the chip something, plant a mistake, ask again. The judge says what no longer fits.
- **Cut the cable.** Two chips talk over four wires, as in [demo 4](../4-any-cable/README.md). Cut, ground, slow down or swap the wires while they do, or pull one chip's power.

## Is this really the chip?

    python demos/6-in-your-browser/run.py       # needs Node and Verilator, 1 min

compares what is inside `index.html` with the originals:

| | Result |
|---|---|
| Devices plugged in: every edge of the chip in the same half clock as in the native simulation | 32 of 32 |
| Two chips on a cable that is cut, grounded, slowed and swapped: every edge of the four wires | the same 1,123 edges |
| The same with each chip once without power | the same 97,883 edges |
| Made-up protocols: wave, timing and program as the Python tools of [demo 3](../3-own-driver/README.md) make them | 400 of 400 |
| Programs in this repository, through the page's assemblers | 164 of 164 and 55 of 55 give the same words |
| Loft bus requests, against `SPEC.md` | 200 of 200 |
| Planted mistakes that the page's judge notices | 9 of 9 |

`build.py` makes `index.html` out of `src/`, the firmware and the four files here. It needs Verilator 5 and Emscripten.

**What this does not show.** Hardware, real pins, noise, or speed: the page runs a few hundred times slower than the chip would. Protocols with pulses near 40 ns sometimes fail, and the page says so.
