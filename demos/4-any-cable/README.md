# Any cable will do

Two chips, four wires, and nobody cares which goes where. Swap them, short two of them, put one on ground, pull the cable out while the chips talk and plug it
in again another way. As long as one wire is good, and as soon as one is good again, **every message arrives once, whole and in order.** A chip may even lose
its power and come back: the other one notices, and they go on.

![Three of four wires are cut, one after the other, and nothing is lost](wave.svg)

    python demos/4-any-cable/run.py                # 40 cables made up by chance, about 2 minutes
    python demos/4-any-cable/run.py --seed 99      # any number gives 40 others

| Cables | Everything arrived |
|---|---|
| Plugged in any order, up to three wires open, on ground, on the supply, touching or slow, some with spikes | 10 of 10 |
| Pulled out and changed at least five times during the talk, at times with no wire left | 10 of 10 |
| Four good wires, of which one to three are cut for good | 10 of 10 |
| One of the two chips loses its power one to three times, for 10 us to 20 ms, and is loaded again | 10 of 10, see below |
| Control: the same program, except that it does not send a lost message again | 0 of 6 |
| Control: the same program, except that it does not listen for a chip that has begun anew | 0 of 3 |

**When a chip loses its power**, what it held is gone: words that it had taken from its host and not brought over, and those that were on their way to it. In this run that
was at most 8 words. The other chip pulls HOST_IRQ, so its host knows that the last words may not have arrived. Everything said after that arrives, once and in order.
Until December 30 the program could not do this: one direction stayed silent for ever.

Each pin has an engine of its own that finds out who answers, and how fast that wire can go, from 0.23 to 7.5 Mbit/s. The byte-engine deals the messages out to
the wires that work and sorts them at the other end. Hosts only put words in and take words out. The program is [`cable.py`](../../verify/cable/cable.py).

**Judge.** Both ends compare what was sent with what came out, word for word. [`verify/paths`](../../verify/README.md) also checks the rules of the link over every order of losses,
and [`verify/again`](../../verify/again/meet.py) every order in which two chips can lose their power and find each other again.

**What this does not show.** It is simulation of the Verilog of two chips, with a simple model of a wire (speed, spikes, pull-up, shorts). While wires touch, two outputs can pull
against each other for a moment; on a board each pin needs a series resistor. No real cable yet.
