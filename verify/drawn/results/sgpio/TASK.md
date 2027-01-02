# SGPIO controller for four drives

SGPIO (SFF-8485) is the small bus between a disk controller and the backplane of a server. The controller sends three lamp bits for every drive (activity, locate, fault), over and over; at the same time the backplane sends three bits for
every drive back, for example "a drive is present". **The chip is the controller**, always for four drives. The backplane is the other end. Times are in nanoseconds (ns) unless marked otherwise.

## Wires

| Wire | Kind | Driven by | At rest |
|---|---|---|---|
| `SCLOCK` | `od` | chip | 1 (let go) |
| `SLOAD` | `od` | chip | 1 (let go) |
| `SDATAOUT` | `od` | chip | 1 (let go) |
| `SDATAIN` | `in` | backplane | 1, or any level |

The chip's three wires are open drain: it pulls a wire low for a 0 and lets go of it for a 1, and never drives it high. Pull-ups make the 1. The backplane never pulls these three wires.

From the time the chip is loaded until the host gives `start`, all three stay at 1 without a change. After `start` the bus never goes back to rest.

## Clock and bits

A **clock** is a rising edge of `SCLOCK` and the falling edge that follows it. Both ends change their data at the rising edge, and **every bit is taken at the falling edge**.

What the chip has to keep, from its first falling edge on, in every clock:

| | min | max |
|---|---|---|
| from one falling edge of `SCLOCK` to the next, and from one rising edge to the next | 10,000 | 10,500 |
| `SCLOCK` low | 4,700 | |
| `SCLOCK` high | 4,400 | |
| `SLOAD`, `SDATAOUT` at their level before the falling edge (setup) | 200 | |
| `SLOAD`, `SDATAOUT` at their level after the falling edge (hold) | 4,400 | |

So the two data wires may change only from 4,400 after a falling edge until 200 before the next; the rising edge of `SCLOCK` lies in that time, and is the natural place. The measurement forgives 10 ns in each of these values.
The clock runs **without a break**: no pause between frames, nor when the host has nothing new.

What the backplane keeps: a bit on `SDATAIN` is right **from 4,200 after the rising edge at the latest until 4,400 after the falling edge**. Outside this time `SDATAIN` may have any level and may change several times.

## Frames

A frame is 12 clocks long, three for each drive, and the next frame follows at once. Number the clocks of a frame 0 to 11:

| Clock | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `SLOAD` | L0 | L1 | L2 | L3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **1** |
| `SDATAOUT`: drive | 0 | 0 | 0 | 1 | 1 | 1 | 2 | 2 | 2 | 3 | 3 | 3 |
| `SDATAOUT`: lamp | activity | locate | fault | activity | locate | fault | activity | locate | fault | activity | locate | fault |
| `SDATAIN`: drive | 0 | 0 | 0 | 1 | 1 | 1 | 2 | 2 | 2 | 3 | 3 | 3 |
| `SDATAIN`: bit | 0 | 1 | 2 | 0 | 1 | 2 | 0 | 1 | 2 | 0 | 1 | 2 |

- `SLOAD` is 1 in the **last** clock of a frame. This tells the backplane that a new frame begins with the next clock.
- L0 to L3 are a pattern of four bits whose meaning is the maker's own; the host gives it. They go out in the first four clocks, while the bits of drives 0 and 1 are on the other wires.
- A lamp bit of 1 (wire high) means that the lamp is on.
- There are no check bits, no addresses and no answers, so the chip has no errors to find. A bit that no drive sends reads as 1, and is reported like any other.

**The beginning.** At `start` the chip pulls `SLOAD` low, at least 200 before the first falling edge of `SCLOCK`. `SLOAD` is then 0 at the first 5 to 24 falling edges (any number of these), then 1 at exactly one; the next clock is clock 0 of the
first frame. The level of `SDATAOUT` does not matter in the clocks before the first frame, and its setup and hold aren't asked for there. What comes on `SDATAIN` in these clocks is meaningless, and is not reported. (So the first falling edge
of `SCLOCK` has no rising edge before it: the wire comes from rest. It counts as the first of the 5 to 24.)

(A backplane switches all lamps off when `SCLOCK`, `SLOAD` and `SDATAOUT` have been 1 for 64 ms. A clock that runs without a break never lets this happen.)

## Worked example

Lamps: drive 0 activity; drive 1 activity and locate; drive 2 fault; drive 3 none. Pattern L0 = 0, L1 = 1, L2 = 1, L3 = 0. For the host that is `set_outputs([1, 3, 4, 0], 6)`. The backplane sends 1 0 0, 1 1 0, 0 0 0, 1 0 1.

| Clock | (11) | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `SLOAD` | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| `SDATAOUT` | | 1 | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 |
| `SDATAIN` | | 1 | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 1 |

After the falling edge of clock 11, `read_inputs()` gives `[1, 3, 0, 5]`.

## Host commands

The host gives one command after the other, never two at a time; one may follow straight after the last one, at any moment of a frame.

Arguments: **`lamps`** is a list of four numbers from 0 to 7, for drives 0, 1, 2, 3. In each, bit 0 (value 1) is activity, bit 1 (value 2) locate, bit 2 (value 4) fault. **`pattern`** is a number from 0 to 15: bit 0 is L0, bit 3 is L3.

**`start(lamps, pattern)`**, no result. Given once, before all others. Starts the bus with these contents; they are in the first frame already. The first falling edge of `SCLOCK` comes after the command is given, and at the latest 200 us after
it is done. Here `pattern` always has L0 = 0, as the standard advises for the first frame.

**`set_outputs(lamps, pattern)`**, no result. Given at the earliest 600 us after `start` was done, then as often as the host likes, also twice in direct succession. Gives new contents for the frames.

- Lamps and pattern change together and only from one frame to the next: every frame has the whole contents of one command, never a mixture.
- The first two frames that begin after the command is done may still have older contents. From the third on, they have the contents of this command (or of one given later). A frame begins at the rising edge of its clock 0.
- Once a frame has had newer contents, older ones don't come back. When commands follow one another quickly, contents that were replaced before they went out may be left out; the last ones always go out.
- Without a new command, the same contents are repeated in every frame, for ever.

**`read_inputs()`**, any time after `start` is done, and as often as the host likes. Result: a list of four numbers from 0 to 7 for drives 0 to 3, in each the first bit on the wire as bit 0 (value 1) and the third as bit 2 (value 4); or `None`.

- The twelve bits are all from **one complete frame**, never from two frames and never from a frame that is still running. A frame is complete with the falling edge of its clock 11.
- It is the newest: the last frame that was complete 20 us before the command was given, or any later one that is complete by the time the result is there. The backplane may send other bits in every frame. Frames that nobody asks for are
  simply replaced by the next, also over many milliseconds.
- As long as no frame has been complete since `start`, the result is `None`. (If the first one becomes complete less than 20 us before the command is given, or while it is being carried out, both `None` and its bits are right.)
