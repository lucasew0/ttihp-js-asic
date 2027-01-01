# A trial, not the chip

The repaired second combined chip (branch `combined-undo-twins-margin`) with one change: the byte-engine keeps up to four instructions ready instead of three
(`DEPTH` in `src/braavos_byte_engine.v`). Nobody has decided to use it.

A word takes four clocks from its request to its turn, so with three places the byte-engine stands still every fourth clock on straight code. With four it does not.
A program that counts time by its own instructions runs at another speed here and has to be counted again.

`python -m fetchahead` proves the longer queue like the one before. `.github/workflows/verify.yaml` runs the other tests, `trials.yaml` lays the chip out up to the
last step before the final wiring.
