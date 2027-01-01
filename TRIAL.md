# A trial, not the chip

The repaired second combined chip (branch `combined-undo-twins-margin`) with two parts added. Nobody has decided to use it.

- **The host port answers sooner.** While the host sends a command and an address, MISO tells how full the queues are. Four more commands read and write a queue
  in one message, and four move MISO half a period earlier for a fast host. Head of `src/braavos_host_spi.v`, tests in `verify/swift`.
- **An engine sees whether a checksum is right**, as lane input 14 (CRC0) or 15 (CRC1), for sums of up to 16 bits. Head of `src/braavos_crc.v`, tests in `verify/sum`.

The golden model in `verify/model` has both, so the proofs and the random programs cover them together. `verify/trial` holds the patches as they were made, one by one;
the proofs of each part use them to compare with the chip before it. Nothing is built for the project's page here.
`.github/workflows/verify.yaml` runs the tests, `trials.yaml` lays the chip out up to the last step before the final wiring, with four settings.

**This branch** also lets the synthesis use clock gates (`SYNTH_CLOCKGATE_*` in `src/config.json`) and builds the whole layout (`gds.yaml`). The Verilog is the same as on
`combined-trials-swift-sum`. Of the settings tried before the final wiring, this one had the most time to spare inside the chip and at the hold checks.
