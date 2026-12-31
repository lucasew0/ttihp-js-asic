# Test changes for the other branches

Changes to tests that the round-the-clock runs needed on other versions of the chip and that are not on those branches.
None touches `src/`. Apply with `git am FILE`.

| File | Fits | What it does |
|---|---|---|
| `combined-undo-twins-planted-bugs.patch` | `combined-undo-twins`, `combined-undo-twins-margin` | A planted bug counts as caught only when a comparison failed, not when a test crashed or could not start |
| `half-clock-two-checks.patch` | `v0.1-half-clock`, both branches above and the first combined chip (`claude/project-thread-a92jdm`) | Two checks were too strict for other random data: the tail of an Ethernet frame, and a random walk through JTAG |
| `combined-flgt-learner.patch` | the first combined chip | The number of fast answers of the learner depends on the random traces |
| `combined-flgt-random-tests.patch` | commit aa94242 | The random tests and the model as used for the first combined chip: `VERIFY_SRC=` its `src/` |
