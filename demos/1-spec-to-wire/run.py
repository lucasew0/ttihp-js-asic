"""An invented bus, from a page of text to an exchange on the wire.

    python demos/1-spec-to-wire/run.py              4,000 exchanges, then 14 planted mistakes that the peer has to notice
    python demos/1-spec-to-wire/run.py --second     480 requests from the second judge, whose author saw only the page (Icarus, 2 min)
    python demos/1-spec-to-wire/run.py --show       the first 20 exchanges, one line each
    python demos/1-spec-to-wire/run.py --picture    draw wave.svg again from the first exchange

SPEC.md is the bus. loft.bit and loft.byte are the chip's program, peer.v is the other end and the judge."""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from common import CHIP, CHIP_COLOR, PEER, SOFT, WORK, Picture, R, Report, at, boot_file, build, read_vcd, together  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

ADDRESS = 5
BITS, BYTES = (open(os.path.join(HERE, f)).read() for f in ("loft.bit", "loft.byte"))


def transfers(bits=BITS, code=BYTES, tick=15, lsb=False, lane=("od", "oe"), poly=0x09, first=(0x7F, 0x2A)):
    """Everything that the host ever writes: two programs and the settings. 15 clocks of 60 MHz are a tick of 0.25 us"""
    p, (words, _) = assemble(bits), basm(code, consts={"ADDRESS": ADDRESS})
    seven, tap, receive = 7 - 1, 1 << 6, 1 << 9                         # seven check bits, taken from engine 0
    return [(R.SRAM_BASE, words),
            (R.BANK_BASE, p.words),
            (R.eng(0, R.E_START), [p.start, p.wrap_target << 8 | p.wrap, tick, 0, R.shift_cfg(16, 16, lsb, lsb), 0, R.lane_cfg({0: set(lane)}),
                                   R.lane_in(R.uio(0))]),
            (R.glob(R.CRC0), [seven | tap | receive, poly, 0, first[0], 0]),
            (R.glob(R.CRC1), [seven | tap, poly, 0, first[1], 0]),
            (R.glob(R.G_PINSEL) + R.uio(0), [R.pinsel(0, 0)]),
            (R.glob(R.G_CTRL), [0x101])]                                # engine 0 and the byte-engine: go. The host's work is done


def swap(text, old, new):
    assert text.count(old) >= 1, old
    return text.replace(old, new, 1)


MISTAKES = {
    "bits go out lowest first": dict(lsb=True),
    "another polynomial, x^7 + x^4 + 1": dict(poly=0x11),
    "an answer's check bits start like a request's": dict(first=(0x7F, 0x7F)),
    "the clock is 7 % slow": dict(tick=16),
    "a 0 is low for 0.25 us too long": dict(bits=swap(BITS, "tsr crc [2]", "tsr crc [3]")),
    "the mark is 0.5 us short": dict(bits=swap(BITS, "mark: 2.5 us low, 1 us high\n        nop [1]", "")),
    "one check bit is missing": dict(bits=swap(BITS, "ld y 6", "ld y 5")),
    "the answer comes too early": dict(code=swap(BYTES, "ldi  r1, 25", "ldi  r1, 5")),
    "the answer comes too late": dict(code=swap(BYTES, "ldi  r1, 25", "ldi  r1, 45")),
    "it does not look at the address": dict(code=swap(BYTES, "cmpi r2, ADDRESS\n        bne  quiet", "cmpi r2, ADDRESS\n        nop")),
    "it does not look at the check bits": dict(code=swap(BYTES, "cmpi r2, 0\n        bne  quiet", "cmpi r2, 0\n        nop")),
    "it does not count the writes": dict(code=swap(BYTES, "addi r2, r2, 1", "nop")),
    "a mark in the middle of a message goes unnoticed": dict(bits=swap(BITS, "jmp !pin l0 start ", "nop ")),
    "the pin pushes the wire high": dict(lane=("oe",)),
}


def simulate(run, name, count, seed, *more, **change):
    args = boot_file(transfers(**change), os.path.join(WORK, "loft", name.replace(" ", "-").replace("%", "") + ".hex"))
    out = subprocess.run([*run, *args, f"+count={count}", f"+seed={seed}", f"+address={ADDRESS:x}", *more], capture_output=True, text=True).stdout
    done = [line.split() for line in out.splitlines() if line.startswith("DONE")]
    wrong = [line[6:] for line in out.splitlines() if line.startswith("WRONG")]
    right, asked, answers, us = map(int, done[0][1:]) if done else (0, count, 0, 0)
    return right, asked, answers, us, wrong, out


def picture(run, path):
    vcd = os.path.join(WORK, "loft", "wave.vcd")
    simulate(run, "right", 1, 1, "+wave=" + vcd)
    w = read_vcd(vcd)
    line, pull = w["line"], w["pull"]
    falls = [t for t, v in line if v == 0 and t > 300]
    p = Picture(800, 292, "A request and its answer on the Loft bus, from the simulation of the chip")
    p.text(20, 26, "One wire, one exchange: the peer writes 0x42 into register 3, the chip answers by itself", 14, weight=600)
    x0, x1 = 20, 780
    rows = ((falls[0], 92, PEER, [("address 5", 0, 4), ("write", 4, 5), ("reg. 3", 5, 8), ("value 0x42", 8, 16), ("check bits", 16, 23)], "request, from the peer"),
            (falls[24], 214, CHIP_COLOR, [("written 1 time", 0, 8), ("value 0x42", 8, 16), ("check bits", 16, 23)], "answer, from the chip"))
    for start, y, color, fields, who in rows:
        t0, t1 = start - 0.6, start + 50.4
        x = lambda t: x0 + (t - t0) * (x1 - x0) / (t1 - t0)  # noqa: E731
        p.text(x0, y - 34, who, 12, color, weight=600)
        p.wave(line, t0, t1, x0, x1, y, 24, color)
        bits = [t for t in falls if start + 1 < t < t1]
        for t in bits:
            p.text(x(t + 1), y + 15, at(line, t + 0.87), 12, mono=True, anchor="middle")
        edges = bits + [bits[-1] + 2]
        p.text(x(start + 1.5), y + 15, "mark", 11, SOFT, "middle")
        for name, a, b in fields:
            p.span(x(edges[a]), x(edges[b]), y + 27, name)
    gap = falls[24] - falls[23]
    p.text(20, 162, f"{gap:.1f} us after the request's last bit began. The page of rules asks for 8 to 12 us. No host takes part.", 12, SOFT)
    p.text(20, 278, "Simulated from the chip's Verilog. 1 is a short low, 0 a long one; each bit lasts 2 us.", 11, SOFT)
    p.save(path)
    assert all(at(pull, t + 0.1) for t in falls[:24]) and not any(at(pull, t + 0.1) for t in falls[24:])


def second(requests=120, seeds=(1, 2, 3, 4)):
    """second-peer/judge.v, as its author left it. Verilator 5.020 repeats itself in $random(seed), so this one needs Icarus"""
    run, simulator = build(CHIP + [os.path.join(HERE, f) for f in ("second-peer/judge.v", "bench2.v")], icarus=True)
    args = boot_file(transfers(), os.path.join(WORK, "loft", "second.hex"))
    r = Report(f"The Loft bus, second judge ({simulator})")
    outs = together([(lambda s=s: subprocess.run([*run, *args, f"+ADDR={ADDRESS:x}", f"+N={requests}", f"+SEED={s}"], capture_output=True, text=True).stdout,)
                     for s in seeds])
    for s, out in zip(seeds, outs):
        done = next((x.split() for x in out.splitlines() if x.startswith("DONE")), ("", 0, requests))
        print("\n".join(x for x in out.splitlines() if x.startswith("  wrong:")), end="")
        r.line(int(done[1]), int(done[2]), f"requests, seed {s}")
    r.end()


def main():
    if "--second" in sys.argv:
        return second()
    run, simulator = build(CHIP + [os.path.join(HERE, f) for f in ("peer.v", "bench.v")])
    if "--picture" in sys.argv:
        return picture(run, os.path.join(HERE, "wave.svg"))
    if "--show" in sys.argv:
        return print(simulate(run, "right", 20, 1, "+verbose")[5])
    fast = simulator.startswith("Verilator")
    r = Report(f"The Loft bus: chip and peer in simulation of the Verilog ({simulator})")
    n = 1000 if fast else 40
    parts = together([(simulate, run, "right", n, s) for s in (1, 2, 3, 4)])
    right, asked, answers = (sum(x[i] for x in parts) for i in range(3))
    r.line(right, asked, f"exchanges as the page wants them: {answers} answers, {asked - answers} silences")
    for x in parts:
        for why in x[4][:3]:
            print("      ", why)
    print("  Planted mistakes in the chip's program. The peer has to notice each one:")
    bad = together([(lambda name=name, change=change: simulate(run, name, 200 if fast else 30, 9, **change),) for name, change in MISTAKES.items()])
    for name, x in zip(MISTAKES, bad):
        r.line(int(bool(x[4])), 1, f"{name}: \"{x[4][0] if x[4] else 'nothing noticed'}\"")
    r.end()


if __name__ == "__main__":
    main()
