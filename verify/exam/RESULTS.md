# The exam: results

Sat once, on December 29, 2026, from 06:00 to 06:20 UTC, on commit `654adce`, unchanged. Nothing had to be asked again. What was asked, how, and what we
expected stands in `PLAN.md`, which was published three hours before.

| subject | questions | predicted | right | as predicted? |
|---|---|---|---|---|
| **driver**: a device with a made-up protocol, 40 to 4,000 ns, brings its own driver; the chip then speaks it | 320 | 313 to 320 | 317 | yes |
| **limit**: the same at 20 to 150 ns, where we know that the chip is often too slow | 320 | 214 to 262 | 257 | yes |
| **hear**: will this listener hear every message? The proof's answer against the Verilog | 140 | 139 to 140 | 139 | yes |
| **cable**: two chips on any four wires, crossed, broken, touching, pulled: nothing may be lost | 120 | 119 to 120 | 120 | yes |
| **crowd**: one chip plays 1 to 112 I2C devices at 400 kHz or 1 MHz | 160 | 159 to 160 | 160 | yes |
| **never**: two chips whose wire format changes with every message, also with noise and with a wrong key | 120 | 119 to 120 | 120 | yes |
| **heal**: three chips in a ring, one of all stored bits turns over; they repair each other | 200 | 197 to 200 | 200 | yes |
| **sing**: the chip turns what it heard into the text and the code of a song for a phone | 160 | 155 to 160 | 159 | yes |
| **model**: 2,000 or so random programs and settings, the Verilog and the golden model in step | 6 | 6 to 6 | 6 | yes |
| **spoiled**: control: a chip with one small mistake in its Verilog must fail (some mistakes change nothing) | 24 | 14 to 24 | 20 | yes |

**1,498 of 1,550 questions right, and all ten numbers lie where we said they would.** The seed is `1c5b991c787df50b51013360429e36b3bf8b00e1c12e55c25fec02b7233c3620`,
the SHA-256 of the nine lines in `weather.txt`.

**What did not go as planned: the weather came late.** From about 03:27 UTC on the weather service handed out no new texts. At 04:11 fewer than eight of the twelve
reports of 03:50 to 03:59 were there. We gave them until 05:00, they did not come, and so the plan's rule for that case counted: the ten minutes an hour later, 04:50 to 04:59. The plan does not
say how long to wait for late reports. At 04:56, before anybody had seen a text of them, we decided: begin when all twelve are there, or at 06:00 with those that are, if
eight or more. At 06:00 it was nine; Seattle, Los Angeles and Anchorage were missing. So whoever runs `dice.py` later may get more lines, and other questions.
Only the nine lines in `weather.txt` count.

## Every question that was not answered right

A `driver` or `limit` question is right if the chip speaks the protocol after the device's lesson and does not before it. `rx`: the device talks, `tx`: it listens.
All 3 of `driver` and 62 of the 63 of `limit` are protocols that the chip did not speak right after the lesson either; in `limit` 16 it did, but got the message right before the lesson too.

- `driver`: 86 (sync2 rx), 136 (async tx), 296 (async tx)
- `limit`: 6 (sync2 rx), 7 (reply both), 15 (reply both), 16 (async rx), 17 (nrz rx), 20 (ppm rx), 28 (ppm tx), 37 (sync rx), 44 (ppm tx), 48 (async rx), 59 (pwm tx), 60 (ppm tx), 62 (sync2 tx), 71 (reply both), 75 (pwm tx), 85 (sync rx), 86 (sync2 rx), 91 (pwm tx), 92 (ppm tx), 95 (reply both), 99 (pwm rx), 102 (sync2 rx), 107 (pwm tx), 108 (ppm tx), 120 (async tx), 122 (manch tx), 124 (ppm tx), 135 (reply both), 138 (manch tx), 139 (pwm tx), 152 (async tx), 154 (manch tx), 155 (pwm tx), 157 (sync tx), 166 (sync2 rx), 174 (sync2 tx), 176 (async rx), 182 (sync2 rx), 183 (reply both), 189 (sync tx), 203 (pwm tx), 204 (ppm tx), 215 (reply both), 223 (reply both), 225 (nrz rx), 230 (sync2 rx), 235 (pwm tx), 242 (manch rx), 245 (sync rx), 246 (sync2 rx), 251 (pwm tx), 252 (ppm tx), 257 (nrz rx), 263 (reply both), 265 (nrz tx), 274 (manch rx), 280 (async tx), 284 (ppm tx), 286 (sync2 tx), 303 (reply both), 306 (manch rx), 311 (reply both), 316 (ppm tx)
- `hear`: 137 (`ppm`). The proof refuses a listener and gives a message that it should hear wrongly; the Verilog did not hear it as the proof said.
- `sing`: 153 (`sync2`, a message of 13 bits). The text was wrong.
- `spoiled`: four chips with a mistake that nobody noticed, in `src/` as Verilog text:

```
1  braavos_bit_engine.v:557 tx_gap <= 5'd0; rx_gap <= 5'd0; tx_wait <= 5'd0; rx_wait <= 5'd0; => tx_gap <= 5'd1; rx_gap <= 5'd0; tx_wait <= 5'd0; rx_wait <= 5'd0;
6  braavos_bit_engine.v:446 else rx_run_n = (b == rx_last) ? rx_run + 4'd1 : 4'd1; => else rx_run_n = (b == rx_last) ? rx_run + 4'd2 : 4'd1;
10  braavos_bit_engine.v:519 if (arg[2]) err_n = 1'b0; => if (!(arg[2])) err_n = 1'b0;
14  braavos_crc.v:77 cfg <= 12'd0; left <= 14'd0; poly <= 32'd0; init <= 32'd0; crc <= 32'd0; => ; left <= 14'd0; poly <= 32'd0; init <= 32'd0; crc <= 32'd0;
```

## What was behind them

Looked at afterwards; it changes nothing in the table.

- `driver` 86, 43.7 ns with two data wires, first message wrong: a limit of the chip that we know (idea 61).
- `driver` 136 and 296, slow protocols of 3.9 and 2.6 microseconds a bit: the chip was right, our judge looked away too early. Its program begins with a rest of about 20 bits, and
  after a message whose last edge comes early the judge stopped watching before the end. To be repaired in `teach/plug.py`.
- `hear` 137: our question was at fault. The Verilog hands bits over only when a word is full; the pulses that the question sent to fill it were too short for this listener. With
  proper ones the Verilog hears exactly the wrong bits that the proof names.
- `spoiled` 1 changes a start value that is overwritten before it is used, so it changes nothing. The other three were not looked into.
