# Twelve protocols that nobody here chose, programmed by somebody who did not know the chip

These rules, the pool and the tools were published before the random value existed that draws the protocols. Nothing in this list changes after the draw. If something has to, [`LOG.md`](LOG.md) says what, when and why.

**Question.** Somebody gets the chip's manual and a page about a protocol. Can they make the chip speak it?

## What is fixed

| | |
|---|---|
| Chip | the Verilog in `src/` of commit `26efc2d` (git tree `31d01454ed353f68be72f26a5767d1ec8052af9b`), unchanged |
| Assemblers and register names | `sw/` in the commit of these rules |
| Manual | `docs/` and `examples/` in the commit of these rules |
| Pool | [`pool.json`](pool.json): 48 two-way and 16 one-way protocols |
| Bench | [`bench.py`](bench.py), [`BENCH.md`](BENCH.md) |
| What each session is told | [`prompts/`](prompts), put together by [`stage.py`](stage.py) |

**The pool** was written by a session that did not know the chip. It had only [this page](prompts/pool.md): 64 real protocols of all fields, with a public description; at most 8 shared wires, 6 from the chip and 5 to it; no two edges meant to be closer than
50 ns; an exchange of at most 300 ms; and none of the protocols that the chip had spoken before, which are listed there. For each protocol it also fixed the speed and the smallest thing that counts as speaking it, for both ends. We took it as it came.

## The draw

The random value is **round 35358412 of drand's network "quicknet"**, which is published on **January 2, 2027, 08:30:00 UTC**. drand is a group of independent organisations that sign the number of each round together; nobody can know the value before its time,
and anybody can check it with their public key. [`draw.py`](draw.py) turns it into 9 two-way and 3 one-way protocols and also decides **which end the chip plays** in each. GitHub's record of the run for the commit of these rules shows that
they were there before.

There is one draw. All twelve are reported, whatever comes out. A protocol is replaced by the next in order only if it turns out to break a condition of the pool, and the log says so.

## Who does what

Every step is done by a fresh session of the same AI model (Claude Opus 5.6, effort "high"), which sees only its own folder. None sees our notes or earlier programs, and none gets help from us.

1. **The test's author** sees the pool's entry and the bench, not the chip. From the public description of the protocol they write `TASK.md`, the page for the programmer, and the judge: a partner that behaves as the standard allows, with random contents, speeds and pauses,
   and that measures what the chip does. They also write a correct device in Python, which the judge has to accept, and at least ten faulty ones, which it has to refuse.
2. **The checker** writes a second device from `TASK.md` alone, before seeing the judge. Then they compare judge, page and standard, and repair what is wrong. After that the judge is closed. Its SHA-256 is published before any programmer starts.
3. **The programmer** has never seen the chip. They get `TASK.md`, the manual, the examples, the assemblers and the simulated chip, and no Verilog, no web and no judge. They may test as much as they like with a test of their own. Then they hand in once.

## What counts

- **First try.** The judge runs every scenario 40 times, with random numbers made from drand's value, the protocol's name and the number of the run. A protocol counts as spoken **only if every run of every scenario is right**. We also give the share of runs.
- **After corrections.** Who fails sees what the judge printed and a recording of the wires of the first failed run, and may hand in again, up to three times. Each time the random numbers are new. This is counted apart, never as a first try.
- **If the judge is wrong.** If a failure shows that the judge demands what `TASK.md` or the standard does not, the judge is repaired, the same first program is judged again unchanged, and both results are reported with the reason.
- **If a session breaks the rules** (looks outside its folder, uses the web as a programmer, takes the bench or the simulated chip apart), its work is thrown away, a new one starts, and the log says so.
  While programmers work, the judges are encrypted, and this repository and our notes are moved out of the way. [`watch.py`](watch.py) goes through a record of every file opened on that computer meanwhile. It can't see whether a session used
  the web or one of its other tools; there we have only the ban, and each session's own word.
- For each program we also say how many instructions it takes, and what the host has to do while the wires are busy.

## What this can't show

Everything is simulation. The programmers are the same AI model that helped to build the chip, in sessions that knew nothing of it; a person would need longer. The judges come from that model too, so a wrong idea of a protocol that author and checker share stays unseen.
The pool's conditions leave out faster and larger protocols. The bench has clean logic levels.

## The rehearsal

Before these rules were fixed we tried the whole procedure once, on the DS1302 clock chip, which is not in the pool. The first program was right in 240 of 240 runs. Its author noted seven places where the manual had made them guess; the answers are now in
[`first-program.md`](../../docs/first-program.md#when-you-need-the-exact-delays-or-a-wire-that-changes-direction). The rehearsal does not count, and after the draw the manual stays as it is.
