# Not today: a dead sensor comes back, and the program never notices

A sensor loses its power for a moment. It comes back asleep, with its settings gone, and the program reads zeros from then on. With the chip on the wire between
the two, the program sees a pause of a few milliseconds and then the right answer.

![One rescue: the device fails, the chip restarts it, repeats its settings and hands on the answer](../../docs/not-today.svg)

    python demos/5-not-today/run.py                # 40 s

| 84 failures while a program reads the sensor | Without the chip | With the chip |
|---|---|---|
| Failures that the program notices | 84 | 0 |
| Readings lost or wrong | 408 of 1,008 | 0 of 1,008 |

The sensor fails in seven ways: no power, all settings forgotten, data line stuck, clock line stuck, hanging, and two that need more than one restart. The chip keeps a
journal of the settings, holds the computer's clock, cuts the sensor's power, repeats the journal and goes on in the middle of the byte. Neither the
computer's program nor the sensor is changed. How it works and more tests: [`docs/not-today.md`](../../docs/not-today.md). The larger campaigns there ran on earlier versions of the chip;
the table above is from this one.

**Judge.** A model of the sensor that never fails says what the program must see.

**What this does not show.** It is simulation of the chip's Verilog, with a model of a sensor. The computer has to accept a clock that is held, for up to 25 ms, and a reading takes about 2.3 times as
long. Not for memories or for commands with an effect outside the sensor.
