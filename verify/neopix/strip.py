"""A strip of addressable LEDs, as strict as the data sheets of three kinds at once. It is told nothing by the sender: it takes the edges of the wire
in nanoseconds. `show(wire, until, n)` returns [(when, [(red, green, blue)] * n)], one entry each time the strip takes over new colours.

    low and high of a bit, ns       0 high      0 low      1 high      1 low     at rest at least
    WS2812B  (Worldsemi)           250- 550    700-1000    650- 950    300- 600       50 us
    WS2812B-V5 (Worldsemi)         220- 380    580-1000    580-1000    580-1000      280 us
    SK6812   (Opsco)               150- 450    750-1050    450- 750    450- 750       80 us

A rest between the longest low of a bit and what the sheet asks for is refused, since no sheet says what happens (real WS2812 take over after about 9 us,
as cpldcpu measured). So is a part of an LED, and a pin that nobody drives.

The chain: the first LED keeps the first 24 bits after a rest, green, red, blue, highest bit first, and hands on what follows. An LED that gets nothing
keeps its colour. What is sent for more LEDs than there are falls off the end."""

PARTS = {"WS2812B": ((250, 550), (700, 1000), (650, 950), (300, 600), 50_000),
         "WS2812B-V5": ((220, 380), (580, 1000), (580, 1000), (580, 1000), 280_000),
         "SK6812": ((150, 450), (750, 1050), (450, 750), (450, 750), 80_000)}


class Bad(Exception):
    pass


def frames(wire, until, part):
    """[(when the last bit's high ended, [24-bit numbers])]"""
    h0, l0, h1, l1, rest = PARTS[part]
    inside = lambda x, w: w[0] - 1e-6 <= x <= w[1] + 1e-6
    first = next((k for k, (_, v) in enumerate(wire) if v == 1), len(wire))
    ev, out, bits = wire[first:], [], []
    if any(v is None for _, v in wire):
        raise Bad("nobody drives the wire")
    for k in range(0, len(ev), 2):
        t = ev[k][0]
        if k + 1 == len(ev):
            raise Bad("the wire stays high")
        high = ev[k + 1][0] - t
        low = (ev[k + 2][0] if k + 2 < len(ev) else until) - ev[k + 1][0]
        one = inside(high, h1)
        if one == inside(high, h0):
            raise Bad(f"{part}: high for {high:.0f} ns at {t:.0f}")
        bits.append(int(one))
        if low >= rest:
            if len(bits) % 24:
                raise Bad(f"{part}: {len(bits)} bits before the rest at {t:.0f}")
            out.append((ev[k + 1][0], [int("".join(map(str, bits[j:j + 24])), 2) for j in range(0, len(bits), 24)]))
            bits = []
        elif not inside(low, l1 if one else l0):
            raise Bad(f"{part}: low for {low:.0f} ns after a {int(one)} at {t:.0f}" + (", at the end" if k + 2 >= len(ev) else ""))
    if bits:
        raise Bad(f"{part}: no rest after the last bit")
    return out


def show(wire, until, n, parts=tuple(PARTS)):
    """All kinds of LED have to see the same."""
    seen = None
    for part in parts:
        now, out = [(0, 0, 0)] * n, []
        for t, words in frames(wire, until, part):
            new = [(w >> 8 & 255, w >> 16, w & 255) for w in words[:n]]
            now = new + now[len(new):]
            out.append((t, now))
        if seen is not None and out != seen:
            raise Bad("two kinds of LED see different things")
        seen = out
    return seen
