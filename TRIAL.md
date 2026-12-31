# A trial, not the chip

The repaired second combined chip (branch `combined-undo-twins-margin`), the same Verilog, with one setting of the layout tools
changed: registers with a common enable share a clock gate instead of having a multiplexer each (`SYNTH_CLOCKGATE_*` in
`src/config.json`). In a layout stopped before the last wiring step it left 1 wire over the limit instead of 683. It is built here
to measure the finished chip. Nobody has decided to use it. The job that puts a build on the project's page is left out here.
