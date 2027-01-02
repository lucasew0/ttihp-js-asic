# The bench

`bench.py` puts something at one end of the wires of a protocol, and a **partner** written in Python at the other. At the near end stands either the chip (its own Verilog, simulated, with a
**solution**: programs for it and the host's side) or a **reference**: the same device written in Python, used only to test the judge. Nothing in this page depends on how the chip works inside.

    python bench.py judge.py solution.py                 the chip
    python bench.py judge.py reference.py --reference    the Python device in its place
    python bench.py -h                                   more runs, one scenario, VCD files, a drawing of the wires

Time is in nanoseconds everywhere, as a float. The chip's clock is 60 MHz; it sees a wire, and moves it, in steps of half a clock (8.33 ns).

## Wires

A judge names them and says which kind each is:

| Kind | Who drives it | When nobody does |
|---|---|---|
| `"in"` | the partner; the chip only listens | high |
| `"out"` | the chip; the partner only listens | high |
| `"od"` | both, open drain: each pulls it low or lets go. A chip that drives it high has failed | high (pull-up) |
| `"io"` | both, push-pull, one after the other. Driving against each other for more than 40 ns is a failure | high (pull-up) |
| `"io-down"` | as `"io"` | low (pull-down) |

Levels are logic levels. Transceivers, carriers that a receiver module removes, and voltages other than 0 and 1 are outside; a differential pair is one wire, or two with opposite levels if the task says so.

## A judge

```python
SIGNALS = {"CLK": "in", "DATA": "io"}          # the wires
IDLE = {"CLK": 1}                              # levels the partner drives from before the chip is loaded (leave it out if there are none)

async def read_one(w):                         # one scenario: an exchange or a few of them, with random contents
    value = w.rng.randrange(1 << 12)
    await w.host("set_position", value)        # tell the host, in the task's words, and wait until it has done it
    await w.delay(5_000)
    w.drive("CLK", 0)
    ...
    w.check(got == value, f"read {got:#x}, should be {value:#x}")

SCENARIOS = {"read one": (read_one, 3_000)}    # name: (function, limit in microseconds after which a run has failed)
```

Each run of a scenario starts with a freshly reset chip, loaded and idle. What `w` can do:

| | |
|---|---|
| `w.now` | ns since the start of the run |
| `w.level(name)` | the level of a wire now |
| `w.drive(name, 0 or 1)`, `w.release(name)` | the partner's side of a wire. On `"od"`, driving 1 is letting go |
| `await w.delay(ns)`, `await w.until(ns)` | wait for a time, or until a moment of the run |
| `await w.edge(name, "rise", "fall" or "any", timeout)` | the next edge after this call: gives its time, or `None` after `timeout` ns. With a list of names it gives `(name, time)` |
| `await w.rise(name, timeout)`, `await w.fall(name, timeout)` | the same, shorter |
| `await w.wait_level(name, level, timeout)` | as soon as the wire has this level, at once if it has it already |
| `w.start(coroutine)` | run something beside; gives a task: `await task`, `task.done`, `task.result`, `task.cancel()` |
| `w.host(command, *args)` | give the host a command from the task. Gives a task at once, so that the partner can work at the same time; `await` it for the command's result. Commands are done one after another |
| `w.check(condition, why)` | note a failure and go on |
| `w.fail(why)` | note a failure and end the run |
| `w.note(text)` | for the log |
| `w.edges(name, since)` | `[(ns, level)]`, everything the wire did from that time on |
| `w.chip_drives(name, since)` | `[(ns, 0, 1 or None)]`, what the chip did with its side; `None`: it let go |
| `w.rng` | random numbers (`random.Random`), the only source of chance: a run must be repeatable |

A run is right if nothing failed. A function that returns has finished; nobody waits for tasks that still run.

A host is a computer on a slow port, not part of the wires: each access of it to the chip takes 0 to 10 us until it begins, and about 7 us for a word. Most commands need several accesses. So a command is done
after 10 us to 1 ms, and a judge should not expect anything of the host while an exchange on the wires is under way, unless the protocol leaves milliseconds for it.

## A reference

```python
class Reference:
    def __init__(self, c):                     # c: as w above, for the chip's side: now, level, drive, release, delay, until, edge, rise, fall, wait_level, start, rng
        self.c = c
        c.release("DATA")                      # idle levels
    async def main(self):                      # runs from the start, for ever if need be
        ...
    async def do(self, command, *args):        # a command from the host; its result is what the task says
        ...
```

## A solution

```python
from braavos import regs as R
from braavos.bitasm import assemble            # the assemblers are in sw/
from braavos.byteasm import assemble as byte_assemble      # gives (words, symbols)

PINS = {"CLK": "ui0", "DATA": "uio0"}          # a pin of the chip for each wire

def load(host):                                # everything the host writes before the wires come to life
    host.setup_engine(0, assemble(TEXT), div=30, ...)
    host.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(0, 0))
    host.write(R.glob(R.G_CTRL), 1)

def do(host, command, *args):                  # a command from the task; returns its result
    ...

def idle(host):                                # optional: called over and over while there is no command, at least 1 us apart
    ...
```

- Pins: `uio0` to `uio7` go both ways, `uo0` to `uo5` are outputs only, `ui0` to `ui4` inputs only. Shared wires need `uio` pins. A wire may have several pins, `["uio0", "uio1"]`: they are joined on the
  board. Two pins that drive a wire against each other are a failure, except on `"od"`.
- `host.write(address, word or words)`, `host.read(address, n=1)` (a number for one word, a list for more), `host.setup_engine(...)` as in `docs/first-program.md`, `host.sleep_us(us)`, `host.irq()` (the level of the
  chip's interrupt pin), `host.now_us()`. `load`, `do` and `idle` are ordinary Python. Only these calls take time on the wires.
- Every access begins 0 to 10 us late, at random, and then takes the time of its bits on a 6 MHz SPI port: 6.7 us for one word written, 10.7 us for one read, 2.7 us for each further word. So the host can't take part in
  anything fast.
- After `load` returns, the bench waits 20 us and then starts to look. From then on the wires must be as the task wants them at rest.
- Python code of the solution may not look at the bench, at the judge or at the simulated chip in any other way.
