"""How small a change is noticed? `python touch/study.py`, 5 minutes, in plain Python (test_touch.py compares that with the chip).
`--recordings`: real buses, 3 minutes."""

import glob
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

from lib.needs import needs  # noqa: E402
from touch import buses  # noqa: E402
from touch.touch import known, news, touch  # noqa: E402

DEVICE = 0x40


def bus(seed, change=None, by=0.0, before=60, after=60, ohm=None):
    """A random bus at 400 kHz with one to four devices. After `before` messages each, "device" DEVICE answers `by` ns later, or the wire is
    loaded with `by` pF more. Returns the news, except that devices are new"""
    rng = random.Random(seed)
    ohm = ohm or rng.choice((1000, 2200, 3300, 4700))
    pf = rng.uniform(30, min(250, 220 / buses.rising(ohm, 1)))          # the line must rise in time for 400 kHz
    w = buses.Bus(rng, rise=buses.rising(ohm, pf), hold=rng.uniform(0, 300), jitter=rng.choice((0.2, 1, 10)), clock_ppm=rng.uniform(-100, 100))
    devices = {DEVICE: rng.uniform(60, 600), **{a: rng.uniform(60, 600) for a in rng.sample(range(0x50, 0x70), rng.randint(0, 3))}}
    for n in range((before + after) * len(devices)):
        if n == before * len(devices):
            if change == "device":
                devices[DEVICE] += by
            elif change == "wire":
                w.rise = buses.rising(ohm, pf + by)
        a = rng.choice(list(devices))
        w.message(a, [rng.getrandbits(8) for _ in range(rng.randint(2, 8))], devices[a], rng.random() < .5)
    return [x for x in buses.count(buses.levels(w.edges)).news if x[1] != "new"]


def main(many=100):
    quiet = [bus(s, before=300, after=0) for s in range(1000, 1000 + 3 * many)]
    print(f"nothing changes: {sum(map(bool, quiet))} of {len(quiet)} buses raise an alarm")
    print("another device at the same address: noticed as such, only as a change of the wire, other addresses reported")
    for by in (30, 40, 50, 60, 80, 100, -30, -40, -50, -60, -80, -100):
        r = [bus(s, "device", by) for s in range(4000, 4000 + 2 * many)]
        named = [(DEVICE, "pull") in x for x in r]
        print(f"  {by:4} ns  {sum(named):4} of {len(r)}  {sum(bool(x) and not n for x, n in zip(r, named)):4}  {sum(any(a != DEVICE for a, _ in x) for x in r)}")
    print("something hung on the wire, noticed at any address")
    for ohm in (1000, 2200, 4700):
        line = []
        for by in (5, 10, 20, 30, 50, 100):
            seen = sum(any(k == "letgo" for _, k in bus(s, "wire", by, ohm=ohm)) for s in range(3000, 3000 + many))
            line.append(f"{by} pF: {seen}")
        print(f"  {ohm} ohm, of {many}  " + ", ".join(line))


def recordings():
    """Real buses from the collection of the sigrok project, which is not part of this repo: set SIGROK_DUMPS to its folder.

    A clock chip (Epson RTC-8564) in 17 recordings at 16 MHz, one after the other through the Python count: how far is a sum from the known
    value? Then an EEPROM board of which there are two recordings with two instruments, through the chip."""
    needs(buses.SIGROK, "sigrok's recordings: git clone https://github.com/sigrokproject/sigrok-dumps and set SIGROK_DUMPS to the folder")
    rng, runs = random.Random(0), []
    for p in sorted(glob.glob(buses.SIGROK + "/i2c/rtc_epson_8564je/8564*.sr")):
        runs += buses.levels(buses.recording(p), rng.uniform(0, 16)) + [(3, 1200)]
    c = buses.Count()
    c.play(runs)
    for (address, letgo), off in sorted(c.off.items()):
        print(f"0x{address:02x} {'letgo' if letgo else 'pull':5}  {len(off):5} sums, off by {min(off)} to {max(off)} units")
    b = touch(63, 40, 2)
    for name in ("", "_scl_analog"):
        buses.play(b, buses.recording(buses.SIGROK + f"/i2c/eeprom_24xx/microchip_24lc64/sainsmart_dds120_powerup{name}.sr")[:9000])
        print(name or "first", {hex(a): [round(x) for x in v] for a, v in known(b, 2).items()}, news(b))


if __name__ == "__main__":
    if sys.argv[1:] == ["--recordings"]:
        recordings()
    else:
        main(*map(int, sys.argv[1:]))
