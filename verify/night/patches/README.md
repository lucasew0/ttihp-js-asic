# Test changes for the other branches

Changes to tests that the round-the-clock runs needed on other versions of the chip and that are not on those branches.
None touches `src/`. Apply with `git am FILE`.

| File | Fits | What it does |
|---|---|---|
| `undecided-combined-undo-twins.patch`, `undecided-combined-undo-twins-margin.patch` | the branch in the name | A failed proof says FAILED with values that show a difference, or UNDECIDED; planted bugs count as caught only with the first |
| `new-programs-combined-undo-twins.patch`, `new-programs-combined-undo-twins-margin.patch` | the branch in the name | A new test: the host changes a program while the engine runs it |
| `half-clock-two-checks.patch` | `v0.1-half-clock`, first combined chip (`claude/project-thread-a92jdm`) | Two checks were too strict for other random data: the tail of an Ethernet frame, and a random walk through JTAG |
| `combined-flgt-learner.patch` | the first combined chip | The number of fast answers of the learner depends on the random traces |
| `combined-flgt-random-tests.patch` | commit aa94242 | The random tests and the model as used for the first combined chip: `VERIFY_SRC=` its `src/` |
