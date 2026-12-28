# NOT TODAY: the chip that keeps a device alive

> What do we say to the god of death? Not today.

A sensor on a long cable loses its power for a moment. It comes back asleep, with all its settings gone, and the
program reads zeros from then on. Or it hangs in the middle of a byte and pulls the bus down with it. Normally
somebody has to notice, cut the power and start the program again.

With BRAAVOS in the line between the two, nobody has to notice. The chip keeps a journal of every setting that the
device has accepted. When the device fails, the chip holds the computer's clock, cuts the device's power, starts it
again, repeats the journal and carries on **in the middle of the byte** at which it stopped. The computer sees a
pause of a few milliseconds. Neither its program nor the device has to be changed.

It is a program, not a circuit: no area, and the byte-engine code is the same on every version of the chip.

![One rescue, recorded in simulation: the device loses its power, the chip restarts it, repeats its settings and hands on the answer](not-today.svg)

## Wiring

| pin | | |
|---|---|---|
| uio0, uio1 | SDA, SCL to the computer | open drain, with pull-ups |
| uio2, uio3 | SDA, SCL to the device | open drain, with pull-ups that hang on the device's switched supply |
| uo0 | power switch of the device | 1: on. Low also during reset and before the chip is set up |

`sw/nottoday/chips.py` gives the writes that set the chip up:

```python
from nottoday import chips
for addr, words in chips.image("combined", address=0x68, canary=(0x1F, 0xA5), reset=0x6B80):
    host.write(addr, words)
# then wait for a word in the mailbox: the device is up and has its canary
```

Settings: power-off time, start-up time, how often to ask before cutting the power, how many power cycles before giving
up, how often to look after an idle device. Word 17 of the SRAM counts the rescues, and the host may read it at any time.

## How it stays exact

1. **A byte from the computer is acknowledged only after the device has acknowledged it.**
2. **A byte from the device is handed on only after the device has shown, later, that it still has its settings.**

The second rule is the interesting one. On an open-drain bus a dead device and a device that sends FF look the same,
and so do zeros from a sleeping sensor and real zeros. So the chip plants a *canary* at the start: a value in a register
that the computer does not use. It fetches the data, then reads the canary, and only then lets the computer have the
data. If the canary is there, the device had not lost its memory before that moment, so the data is good.

A power cycle wipes the device, so repeating the journal leaves every setting written exactly once.

The device's own reset command (for example 80 to register 6B) empties the journal, since the computer meant it. The chip then
plants its canary again, which costs one restart.

## What was tested

Everything here is simulation of the chip's Verilog. No real chip and no real sensor yet.

`verify/nottoday/campaign.py` draws random jobs (settings, readings, pauses, other addresses, 100 to 400 kbit/s) and breaks
the device at random moments, up to three times per job, in seven ways: no power, forgets everything, holds SDA, holds
SCL, hangs, needs three restarts, holds SDA again after the restart. The computer must see exactly the same bytes as
with a device that never fails, and the device must end with the same registers. An independent model gives the answer.

Results with the finished program, on jobs that were not used while it was written:

| test | failures | noticed by the computer |
|---|---|---|
| random jobs, combined chip | 480 | 0 |
| random jobs, half-clock chip | 480 | 0 |
| random jobs, v0.1 | 480 | 0 |
| random jobs, VLIW v0.3.5 | 480 | 0 |
| a second failure while the chip is busy with the first, mostly in the last moments of the rescue (combined, VLIW) | 480 | 0 |
| jobs that write the same few registers again and again | 160 | 0 |
| two I2C cores written by somebody else (Forencich's `i2c_master` and `i2c_slave`), the chip between them | 36 | 0 |

In half of the jobs the computer ends some readings with the STOP, or begins anew, inside the clock of the last
acknowledge. Recordings of real buses show controllers that do this.

- 210 random jobs without a failure on the four chips, all with such a computer: nothing restarted, nothing different.
- v0.3.7 of the VLIW chip has the same Verilog as v0.3.5. Run again with its own assembler: 640 random failures, 240 double
  ones and 40 jobs without a failure, nothing noticed.
- Device away for longer than the chip is willing to wait, 160 times: the computer always gets an error, never a hang, and
  everything that was acknowledged is in the device in the end.
- Motion sensor, broken 84 times while a simple program reads it (`demo.py`): without the chip all 84 failures reach the
  program, and 408 of 1,008 readings are lost or wrong. With the chip: 0 and 0.
- 14 versions of the program broken on purpose (`mutants.py`): the tests notice 13. The last one leaves out a check that a
  later one repeats, which nobody outside can see.

The first round of these tests had 3 differences in 3,840 failures: one wrong setting in the test (the canary's value was
by chance the same as the register's value after power-up) and two mistakes in the program. The second round had none in
another 3,840. Then the computer that stops inside the last clock was added, and 20 of 24 jobs went wrong without any
failure at all. The numbers above are from after that correction.

To repeat it: `cd verify/nottoday; python3 demo.py; python3 campaign.py random 0 40; python3 mutants.py`, and after
`verify/cores/fetch.sh` also `python3 outside.py`. `test/test_nottoday.py` is the short version in the chip's own tests.

Five mistakes in the program came to light this way and are fixed: a lone register number 0 emptied the journal; a
reading that ended before its first byte made the next one hang; and a device that died a second time, in the last
fraction of a millisecond of its rescue and in the middle of a write, had that write refused. And three failures within one reading
were too many; now the setting for the number of restarts counts there too. The fifth: after a STOP inside the last clock the chip
kept a byte ready and sent it into the next message.

## Limits

- **It is slower.** The chip has to have the whole answer and the canary before it hands on the first byte. Reading 14
  bytes at 400 kbit/s takes 1.05 ms instead of 0.45 ms. A computer that does not allow clock stretching cannot be used.
- **The pause** is 7 to 8 ms for most failures, 25 ms when the clock line is stuck, and more if the device starts slowly.
  SMBus allows 25 ms, so a strict SMBus computer may give up on the longest ones.
- **Not for writes with an effect outside the device's registers**: EEPROM cells, a motor step, "send now". They would be
  done again. Also not for registers that change when they are read, such as FIFO ports, because the chip reads ahead.
- **It needs a register to spare for the canary.** Without one it still mends a device that is silent or hangs, but it
  cannot see that a device has lost its settings while it kept answering. The canary's value must differ from what that
  register holds after power-up.
- **The journal has 70 words**, about 35 single settings. A newer write to the same registers replaces the older one.
  When it is full, the chip refuses the write instead of forgetting something silently.
- **It gives up in the end**: after five restarts without success, five failures within one reading, or three on the same byte
  of a write. Then the computer gets a refusal, not a hang.
- **I2C, one device, up to 400 kbit/s.** The method needs only that the chip can make the computer wait. SPI has no way
  to do that; UART and Modbus would need a program of their own.
- A device whose settings must be written in a certain order works in mode 0, which keeps every write as it was. There
  each reading has to begin with its register number.

## What is new and what is not

Repeating a log after a crash is old. The closest relatives we found:

- *Shadow drivers* (Swift and others, Recovering Device Drivers, OSDI 2004): software in the operating system logs the
  settings, restarts a crashed driver and repeats them while the application waits. It covers failures of the driver, not of
  the hardware.
- US 7,284,149 (filed 2002): a program in the host keeps a copy of a USB device's registers and restores them after a
  short disconnection. It needs its own driver.
- Linux regmap (`regcache_sync`) writes kept registers back after a chip has lost its power, when the driver asks for it.
- Bus buffers and patents for stuck I2C buses free the bus with clock pulses or a reset. They do not restore settings.

What we have not found anywhere is the same thing done inside the wire: with an unchanged computer and an unchanged
device, in the middle of a byte, and with a check that finds a device which has lost its settings before its data is passed on. We looked by keyword
through the documents of 323 public entries to this contest and through patents and papers. That is a search, not a proof.
