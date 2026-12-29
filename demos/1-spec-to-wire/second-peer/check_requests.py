"""Read the judge's own messages off the wire (with a sensor that does nothing) and hold them to SPEC.md."""
import sys
from collections import Counter

def rem(start, d):                      # (d * x^7 + start * x^16) mod x^7 + x^3 + 1, by long division
    v = (d << 7) ^ (start << 16)
    for k in range(22, 6, -1):
        if v >> k & 1:
            v ^= 0b10001001 << (k - 7)
    return v
def catalogue(data, start):             # the same register over bytes, to meet a published value
    c = start
    for b in data:
        for i in range(7, -1, -1):
            f = (c >> 6 ^ b >> i) & 1
            c = (c << 1 & 0x7f) ^ (9 if f else 0)
    return c
assert catalogue(b"123456789", 0) == 0x75            # CRC-7/MMC, the published check value
assert all(rem(s, d) == catalogue(d.to_bytes(2, "big"), s) for s in (0x7f, 0x2a) for d in range(0, 65536, 7))

ed = [(float(l.split()[1]), l.split()[2]) for l in open(sys.argv[1]) if l.startswith("E ")]
if ed[0][1] == "1": ed = ed[1:]
pulses = [(ed[i][0], ed[i + 1][0]) for i in range(0, len(ed) - 1, 2)]
msgs, cur = [], []
for p in pulses:
    if cur and (p[1] - p[0] > 1850 or p[0] - cur[-1][0] > 4500): msgs.append(cur); cur = []
    cur.append(p)
msgs.append(cur)
RATES = [1.0, 0.97, 1.03] + [x / 10000 for x in range(9700, 10301)]
E = 100.5; seen = Counter(); prev = None
for m in msgs:
    mark = m[0][1] - m[0][0] > 1850
    lows = [b - a for a, b in m]
    bits = [int(l < 875) for l in (lows[1:] if mark else lows)]
    nom = ([(2500, 3500)] if mark else []) + [((500 if b else 1250), 2000) for b in bits]
    # one rate for the message: every low and every bit within 0.1 us, and every edge within 0.1 us of a fixed grid
    ok = False
    for s in RATES:
        place = 0; off = []; loc = True
        for i, (lo, le) in enumerate(nom):
            off += [m[i][0] - m[0][0] - place, m[i][1] - m[0][0] - place - lo * s]
            loc &= abs(lows[i] - lo * s) <= E + 2.6
            if i + 1 < len(nom): loc &= abs(m[i + 1][0] - m[i][0] - le * s) <= E + 2.6
            place += le * s
        if loc and max(off) - min(off) <= 2 * E + 5: ok = True; break
    assert ok, ("off the page", m[0][0])
    if len(bits) == 23 and mark:
        v = int("".join(map(str, bits)), 2); d, c = v >> 7, v & 127
        kind = "request" if c == rem(0x7f, d) else "answer" if c == rem(0x2a, d) else "wrong check"
        if kind != "wrong check": kind += ", our address" if d >> 12 == 5 else ", other address"
    else: kind = "cut short" if mark else "no mark"
    if prev:
        gap = m[0][0] - prev[1]         # since the last fall of the message before
        if kind.startswith("answer") and 8000 <= gap <= 12000: seen["played by the judge as a neighbour"] += 1
        elif prev[0] == "cut short" and gap < 4000: seen["cut short by a new mark"] += 1
        elif prev[2]: assert gap >= 2150, "too soon after an answer"
        else: assert gap >= 21900, ("too soon after silence", gap, m[0][0])
    prev = (kind, m[-1][0], kind.startswith("answer") and prev and 8000 <= m[0][0] - prev[1] <= 12000)
    seen[kind] += 1
print("the judge's own messages: %d, all on the page:" % len(msgs), dict(seen))
