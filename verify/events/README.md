# Every order of events

Tests send good messages, and perhaps a few bad ones. Here the other side of the wires may do anything: from every situation that a program can
reach, every line is changed, until nothing new turns up. Then no sequence is left out, however long and with whatever data.
This is explicit-state model checking (as in SPIN), with a real instruction set below and a bus standard as the property.

- `walk.py`: the walk, on the Python engine that is proved equal to the Verilog; `on_the_chip` repeats every change on the Verilog of the whole chip.
- `i2c.py`, `spi.py`: the rules of the bus, and target programs that keep them. `python events/i2c.py` also shows where the older samples
  (`test/test.py`, `cores/firmware.py`) lose their place: after a message that is cut short.
- `mistakes.py`: one mistake at a time in the I2C program, found by the walk or by another person's I2C controller (5 minutes).

Limits: one engine; one line changes at a time and the program comes to rest before the next, so nothing is said about speed
(`opponent/` and `timing/` do that); programs that make their own clock are not covered.
