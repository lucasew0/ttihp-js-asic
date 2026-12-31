"""How many clocks does an instruction of the byte-engine take, if nobody else wants the bus?

Measured on the Verilog and shown to be what the golden model does by granted/test_granted.py. Up to idea 98 our time calculations (soon/, beam/slack.py, harmless/)
said 4, and 6 for LD and IN, which nobody had ever measured."""

COST = {4: 8, 6: 8, 5: 6, 7: 6, 11: 6}      # LD, IN; ST, OUT; WAITEV if the event is there already


def clocks(word):
    return COST.get(word >> 12, 5)


HOST = 64                                   # a word from or to the host is 16 bits, and SCK is at most a quarter of the clock (docs/ ask for an eighth)
AHEAD = 32                                  # but a read begins with two words fetched only half as far apart: the second one ahead of its time


def beside_host(n):
    """The same work while the host talks without a pause: each of its words may take the bus for one clock (granted/ saw that this was missing too)"""
    k = 0
    while k < (n + k - 1 + AHEAD) // HOST + 1:
        k += 1
    return n + k
