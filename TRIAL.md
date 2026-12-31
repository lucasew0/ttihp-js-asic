# A trial, not the version we hand in

`verify/never/` on the chip of `combined-undo-twins`: two chips that change the format of every message, with slots half as long, because the byte-engine fetches ahead. Simulation: 29 of 29 tests at both speeds.

    cd verify && NEVER_FAST=1 python -m pytest never

It starts from an older version of the program. The newer one, which also survives accidents, is on `claude/project-thread-b0jedm` and has not been made faster yet.
