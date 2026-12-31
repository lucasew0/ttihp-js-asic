# A trial, not the chip

The repaired second combined chip (branch `combined-undo-twins-margin`) with a small block that lets it start by itself: it reads
its program from an ordinary SPI flash, without a computer (`docs/architecture.md`, 7.1). It is built here to see whether the
layout still has its timing, because the flash shares the pins uio0 to uio7 with the engines, behind a multiplexer. Nobody has
decided to use it. The job that puts a build on the project's page is left out on this branch.
