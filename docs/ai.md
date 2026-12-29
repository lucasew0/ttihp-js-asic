# How we used AI, and what that means for you

**What the AI did.** Claude (Anthropic) and Codex (OpenAI) wrote most of the Verilog, the assemblers, the firmware, the tests, the layout scripts and these pages. Commits made by
Claude say so in their last lines (`Co-Authored-By`), so `git log` shows which ones.

**What people did.** The team set the goal and the priorities, chose between designs, asked for the tests that matter most, and decides what is submitted.

**Why that matters.** When one AI writes the chip, the model of the chip and the tests, they can share a misunderstanding, and then everything passes. We treated that as the main risk:

| Risk | What we did about it |
|---|---|
| The tests share the chip's mistakes | Judges that the AI did not write: sigrok's decoders, nine public cores, a RISC-V processor, a LoRa receiver |
| The AI picks protocols that suit the chip | 45 real ones in the order of a hash, and random invented ones with a hash as the seed |
| A test that cannot fail | Controls that must fail: a lost pulse, a moved edge, another device's program. 47 faults planted in the Verilog |
| A judge that is blind where the program is wrong | A second judge from a session that had seen only the rules. It found a real mistake in our first demo |
| Rare cases that nobody thought of | Proofs for every state and input, and random programs beside a model |
| A claim that sounds better than it is | Failures are counted and printed; each page says what it does not show |

**What is still open.** The Python model was written by the same AI with the Verilog in view, so the proofs show that the two agree, not that both are right. The firmware was written by an AI that
knew the chip, so the 45 protocols show what the chip can do, not how easily somebody else could do it. A session that did not know the chip [managed one bus](../examples/unseen/README.md) from the documentation, but it was the same AI model. In
the first demo the AI wrote the page, the program and the peer; a second judge came from a session that saw only the page, and it found a mistake. And nobody has seen the chip
run on hardware.
