# Can this program ever break the protocol's timing?

A test runs a program with some data and looks at the wire. This checker looks at the program and gives **every** time that can pass
between two edges of its own lanes: whatever the data, whatever the other end does, and however late the host is. It takes less than a
second for most programs, needs no simulation and no change to the chip.

    python verify/timing/rules.py ir_nec -v

    ir_nec   host   pulse to pulse: 0, 1, leader (sigrok: 5 %), or a rest of 30 ms
                    all, in us: 1125, 2250, 1.371e+04, 1.441e+04-any, 1195-any (host late)

- `kept`: no way through the program breaks the rule. `broken`: some data breaks it. `host`: only a host that lets a queue run dry (or full)
  breaks it. `other`: only when the program waits for the other end.
- `check.py` walks through every situation with the Python model of the engine that `prove/` shows equal to the Verilog. The message,
  the pins and the queues may do anything.
- `rules.py` holds the rules of 15 programs. A rule says between which edges, and which times are allowed.
- `against_chip.py` tests the checker: random programs in the Verilog must never do what it ruled out.
- `mistakes.py` plants wrong delays and compares the checker with a sigrok test.

Limits: one engine at a time, and times between its own lanes only (not from another chip's edge). Programs that recover a clock from
the edges of a line (DPLL) are not covered, nor is a tick of one clock. The answer can name a time that never happens, when two things
from outside that depend on each other are taken as free; it must not miss one. It says nothing about the content of a message. Programs with
long counters and long rules can have too many situations.

Related: PRET machines and timed automata ask the same question for processors and models; MarcosAsh's and parthDOOM's entries to this contest
put a timing check or booked edges into the chip. Here the check is outside, and uses the proved model.
