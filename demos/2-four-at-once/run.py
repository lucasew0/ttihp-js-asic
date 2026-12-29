"""Four protocols at once, each compared with its run alone.

    python demos/2-four-at-once/run.py              40 rounds with new data: each protocol alone, all four together, and a control
    python demos/2-four-at-once/run.py --picture    draw wave.svg again

engine 0   the sensor on the Loft bus of demo 1: it hears a request, decides and answers
engine 1   UART, 3 Mbit/s, 8N1, without a pause
engine 2   WS2812 LEDs, 800 kbit/s
engine 3   SPI controller, 7.5 MHz, mode 0, both directions"""

import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ONE = os.path.join(HERE, "..", "1-spec-to-wire")
sys.path[:0] = [os.path.join(HERE, "..")]
from common import CHIP, CHIP_COLOR, INK, PEER, SOFT, WORK, Picture, R, Report, boot_file, build, read_vcd, sigrok, together  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

UART = """
        set l0=1 [7]
        wait txavail
.wrap_target
        out l0 tsr                  ; ten bits a word: start, eight data bits, stop
.wrap
"""
LEDS = """
        set l0=0
        wait txavail
.wrap_target
        set l0=1 [1]                ; a bit lasts 1.25 us and is high for 0.31 us in a 0, for 0.78 us in a 1
        out l0 tsr [2]
        set l0=0 [2]
.wrap
"""
SPI = """
.wrap_target
        set l3=1 [7]                ; four words, then the device is let go
        wait txavail
        set l3=0 [1]
        ld y 3
word:   ld x 15
bit:    out l1 tsr side 0 [1]
        in l2 side 1
        jmp x-- bit
        jmp y-- word
        set l0=0 [1]
.wrap
"""
RUN, ENDLESS, TO_MEMORY, RING64, FEEDER = 0x80, 8, 4, 5 << 4, 0xC0
AT = {1: 128, 2: 192, 3: 256, "in": 320}            # 64 words of memory each
US = 500                                            # compared and read: this long from the start
NAMES = "Loft bus", "UART", "LEDs", "SPI"
WIRES = ("loft",), ("uart",), ("leds",), ("sck", "mosi", "miso", "cs")


def data(seed):
    r = random.Random(f"four {seed}")
    return [r.randrange(256) for _ in range(64)], [r.getrandbits(24) for _ in range(32)], [r.getrandbits(16) for _ in range(64)]


def transfers(seed, engines):
    chars, colors, words = data(seed)
    loft, _ = basm(open(os.path.join(ONE, "loft.byte")).read(), consts={"ADDRESS": 5})
    one, two, four = {0: {"oe"}}, {0: {"od", "oe"}}, {0: {"oe"}, 1: {"oe"}, 3: {"oe"}}
    setup = (  # program, clocks per tick, bits per word, lowest first, lanes, inputs, first levels, pins
        (open(os.path.join(ONE, "loft.bit")).read(), (15, 0), 16, False, two, (R.uio(0), 0, 0, 0), 15, {R.uio(0): 0}),
        (UART, (20, 0), 10, True, one, (0, 0, 0, 0), 15, {R.uo(0): 0}),
        (LEDS, (9, 96), 12, False, one, (0, 0, 0, 0), 0, {R.uo(1): 0}),
        (SPI, (2, 0), 16, False, four, (0, 0, R.ui(0), 0), 8, {R.uo(2): 0, R.uo(3): 1, R.uo(4): 3}))
    out = [(R.SRAM_BASE, loft), (AT[1], [0x200 | c << 1 for c in chars]), (AT[2], [v for c in colors for v in (c >> 12, c & 0xFFF)]), (AT[3], words),
           (AT["in"], [0] * 64), (R.glob(R.CRC0), [6 | 1 << 6 | 1 << 9, 9, 0, 0x7F, 0]), (R.glob(R.CRC1), [6 | 1 << 6, 9, 0, 0x2A, 0])]
    for e, (text, tick, bits, lsb, lanes, sees, levels, pins) in enumerate(setup):
        p = assemble(text)
        out += [(R.BANK_BASE + 32 * e, p.words),
                (R.eng(e, R.E_START), [p.start, p.wrap_target << 8 | p.wrap, *tick, R.shift_cfg(bits, 16, lsb, False), 0, R.lane_cfg(lanes),
                                       R.lane_in(*sees[:2]), R.lane_in(*sees[2:]), 0]),
                (R.eng(e, R.E_PC), [levels])]
        out += [(R.glob(R.G_PINSEL) + pin, [R.pinsel(e, lane)]) for pin, lane in pins.items()]
    for channel, (e, at, way) in enumerate(((1, AT[1], 0), (2, AT[2], 0), (3, AT[3], 0), (3, AT["in"], TO_MEMORY))):
        out += [(R.glob(FEEDER + 4 * channel + 1), [at]), (R.glob(FEEDER + 4 * channel), [RUN | ENDLESS | RING64 | way | e])]
    return out + [(R.glob(R.G_CTRL), [sum(1 << e for e in engines) | 0x100])]


def simulate(run, seed, engines):
    name = os.path.join(WORK, "four", f"{seed}-{''.join(map(str, engines))}")
    args = boot_file(transfers(seed, engines), name + ".hex")
    out = subprocess.run([*run, *args, f"+seed={seed}", f"+us={US}", f"+wave={name}.vcd", *["+loft"] * (0 in engines)], capture_output=True, text=True).stdout.splitlines()
    done = next(([int(x) for x in s.split()[1:]] for s in out if s.startswith("DONE")), [0, 1, 0])
    waves = read_vcd(name + ".vcd")
    end = min(w[0][0] for w in waves.values()) + US                     # the last exchange on the Loft bus may take a little longer
    waves = {n: [x for x in w if x[0] < end] for n, w in waves.items()}
    os.remove(name + ".vcd")
    return dict(loft=done, wrong=[s[6:] for s in out if s.startswith("WRONG")], got=[int(s.split()[1], 16) for s in out if s.startswith("GOT")], waves=waves)


def judge(seed, run):
    """Is each protocol right, by somebody else's reading of the wires? [(right, what was read)]"""
    chars, colors, words = data(seed)
    w = run["waves"]
    read = [int(x, 16) for x in sigrok(w, {"rx": "uart"}, "uart:baudrate=3000000:rx=rx", "uart=rx-data", 20)]
    lamps = [int(x.lstrip("#"), 16) for x in sigrok(w, {"din": "leds"}, "rgb_led_ws281x:din=din", "rgb_led_ws281x=rgb", 20)]
    lamps = [(v >> 8 & 0xFF) << 16 | (v >> 16) << 8 | v & 0xFF for v in lamps]          # sigrok says red, green, blue; the wire green first
    pins = {"clk": "sck", "mosi": "mosi", "miso": "miso", "cs": "cs"}
    out, back = ([int(x, 16) for x in sigrok(w, pins, "spi:clk=clk:mosi=mosi:miso=miso:cs=cs", f"spi={x}-data", 10)] for x in ("mosi", "miso"))
    both = [b for v in words for b in (v >> 8, v & 0xFF)]
    want = [0xA5 if i % 8 == 0 else both[(i - 1) % 128] ^ 0xFF for i in range(len(out))]
    memory = sorted(run["got"]) == sorted(want[2 * i] << 8 | want[2 * i + 1] for i in range(64)) if len(out) > 200 else False
    ring = lambda got, all_, least: len(got) >= least and all(v == all_[i % len(all_)] for i, v in enumerate(got))  # noqa: E731
    right, asked, answers = run["loft"]
    return [(right == asked and answers > 0 and not run["wrong"], f"{answers} answers"), (ring(read, chars, 100), f"{len(read)} bytes"),
            (ring(lamps, colors, 10), f"{len(lamps)} colors"), (ring(out, both, 200) and back == want[:len(back)] and memory, f"{len(out)} bytes each way")]


def one_round(run, seed):
    together_, alone = simulate(run, seed, (0, 1, 2, 3)), [simulate(run, seed, (e,)) for e in range(4)]
    same = [all(together_["waves"][w] == alone[e]["waves"][w] for w in WIRES[e]) for e in range(4)]
    edges = [sum(len(together_["waves"][w]) - 1 for w in WIRES[e]) for e in range(4)]
    return judge(seed, together_), same, edges, control(seed, together_)


def control(seed, run):
    """The same record without one pulse, chosen by chance, on each of three wires: does the judge refuse it? The Loft bus had its control in demo 1"""
    r, waves = random.Random(f"spoil {seed}"), dict(run["waves"])
    for wire in ("uart", "leds", "mosi"):
        k = r.randrange(5, len(waves[wire]) * 3 // 4)
        waves[wire] = waves[wire][:k] + waves[wire][k + 2:]
    return [not good for good, _ in judge(seed, dict(run, waves=waves))[1:]]


def picture(run, path):
    w = simulate(run, 3, (0, 1, 2, 3))["waves"]
    fall = [t for t, v in w["loft"] if v == 0]
    a = next(t for t in fall if t > w["loft"][0][0])
    p = Picture(800, 330, "Four protocols on one chip at the same time, from the simulation")
    p.text(20, 26, "Four protocols at once, one on each engine", 14, weight=600)
    rows = (("Loft bus", "loft"), ("UART 3 Mbit/s", "uart"), ("WS2812 LEDs", "leds"), ("SPI clock", "sck"), ("SPI out", "mosi"), ("SPI in", "miso"))
    t0 = next(t for t in fall if t - a > 55 - 1)
    t0, t1 = t0 - 1.0, t0 + 11.0
    for i, (label, name) in enumerate(rows):
        y = 74 + 40 * i
        p.text(20, y - 6, label, 12)
        p.wave(w[name], t0, t1, 130, 780, y, 22, PEER if name == "miso" else CHIP_COLOR, 1.5)
    p.text(20, 300, f"{t1 - t0:.0f} us of 500. Orange: the chip sends. Blue: the SPI device does. Each wire is to the clock the same as when its protocol runs alone.", 12, SOFT)
    p.text(20, 317, "Simulated from the chip's Verilog.", 11, SOFT)
    p.save(path)


def main():
    run, simulator = build(CHIP + [os.path.join(ONE, "peer.v"), os.path.join(HERE, "bench.v")])
    if "--picture" in sys.argv:
        return picture(run, os.path.join(HERE, "wave.svg"))
    fast = simulator.startswith("Verilator")
    seeds = range(1, 41 if fast else 5)
    r = Report(f"Four protocols at once, in simulation of the Verilog ({simulator})")
    rows = together([(one_round, run, s) for s in seeds])
    for e, name in enumerate(NAMES):
        read = sum(int(x[0][e][1].split()[0]) for x in rows)
        r.line(sum(x[0][e][0] for x in rows), len(rows), f"rounds {name}: right beside the three others, {read:,} {rows[0][0][e][1].split(' ', 1)[1]}")
    for e, name in enumerate(NAMES):
        r.line(sum(x[1][e] for x in rows), len(rows), f"rounds {name}: no edge moves against the run alone ({sum(x[2][e] for x in rows):,} edges)")
    for e, name in enumerate(NAMES[1:]):
        r.line(sum(x[3][e] for x in rows), len(rows), f"rounds {name}: refused when one pulse is taken out of the record")
    r.end()


if __name__ == "__main__":
    main()
