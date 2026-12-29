"""python delays.py RUN/final OUT: makes a finished layout ready for `make DELAYS=OUT/slow.sdf`, the tests on its gates with real delays.

OUT gets the netlist, slow.sdf, typ.sdf, fast.sdf and the cell models. Icarus (13 or newer) needs some help: plain names, a finer time
step, and the delay of each wire added to the cell behind it, since attaching the wires one by one takes far too long. It has no
timing checks, so setup and hold stay the timing report's job: here a signal that is late is simply seen too late."""

import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PDK = os.path.join(os.environ.get("PDK_ROOT", ""), os.environ.get("PDK", "ihp-sg13cmos5l"))


def plain(name):
    return re.sub(r"\W", "_", name)


def netlist(text):
    text = "".join(line for line in text.splitlines(True) if not re.match(r"\s*sg13\w+_(decap|fill)_", line))
    old = set(re.findall(r"\\(\S+)\s", text))
    new = {plain(n) for n in old}
    assert len(new) == len(old) and not new & set(re.findall(r"[A-Za-z_]\w*", re.sub(r"\\\S+\s", " ", text))), "two names become one"
    return re.sub(r"\\(\S+)\s", lambda m: plain(m[1]) + " ", text)


def delays(text, longest):
    text = re.sub(r"\n  \(TIMINGCHECK\n(?:    .*\n)*  \)", "", text)
    text = text.replace("(IOPATH RESET_B Q () ", "(IOPATH RESET_B Q (0.000:0.000:0.000) ")
    text = re.sub(r" \((VOLTAGE|TEMPERATURE|PROCESS) .*\n", "", text)
    text, wire = re.sub(r"\\(.)", "_", text), {}
    for pin, up, down in re.findall(r"\(INTERCONNECT \S+ (\S+) \([\d.]+:([\d.]+):[\d.]+\)(?: \([\d.]+:([\d.]+):[\d.]+\))?\)", text):
        wire[pin] = (max if longest else min)(float(up), float(down or up))

    def cell(m):
        name = re.search(r"\(INSTANCE ?(\S*)\)", m[0])[1]

        if not name:
            return ""
        # one delay for each path, the longest (or shortest): Icarus leaves out those that depend on another input
        paths = {}
        for a, b, both in re.findall(r"\(IOPATH (\([^)]*\)|\S+) (\S+) ((?:\([\d.:]*\) ?)+)\)", m[0]):
            add = wire.get(f"{name}.{a.strip('()').split()[-1]}", 0)
            paths.setdefault((a, b), []).append([float(v) + add for v in re.findall(r"\([\d.]+:([\d.]+):[\d.]+\)", both)])
        lines = ["".join(f" ({(max if longest else min)(v):.3f})" for v in zip(*many)) for many in paths.values()]
        return (m[0][:m[0].index("(ABSOLUTE")] + "(ABSOLUTE\n" + "".join(f"    (IOPATH {a} {b}{v})\n" for (a, b), v in zip(paths, lines))
                + "   )\n  )\n )")
    text = re.sub(r"\n \(CELL\n(?:  .*\n)* \)", cell, text)
    # the memory: one delay for the whole output word, since Icarus does not take single bits
    bits = re.findall(r"\(IOPATH A_CLK A_DOUT\[\d+\] \(([\d.]+)\) \(([\d.]+)\)\)\n", text)
    assert len(bits) == 16
    up, down = ((max if longest else min)(map(float, x)) for x in zip(*bits))
    return re.sub(r"(    \(IOPATH A_CLK A_DOUT\[\d+\] .*\n)+", f"    (IOPATH A_CLK A_DOUT ({up:.3f}) ({down:.3f}))\n", text)


if __name__ == "__main__":
    src, out = sys.argv[1:]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "netlist.v"), "w") as f:
        f.write(netlist(open(glob.glob(os.path.join(src, "nl", "*.nl.v"))[0]).read()))
    for sdf in glob.glob(os.path.join(src, "sdf", "*", "*.sdf")):
        corner = re.search(r"_(slow|typ|fast)_", os.path.basename(sdf))[1]
        with open(os.path.join(out, corner + ".sdf"), "w") as f:
            f.write(delays(open(sdf).read(), corner != "fast"))
    cells = glob.glob(os.path.join(PDK, "libs.ref", "*_stdcell", "verilog", "*.v"))
    assert cells, "set PDK_ROOT"
    with open(os.path.join(out, "cells.v"), "w") as f:
        for model in sorted(cells, reverse=True) + sorted(glob.glob(os.path.join(HERE, "sram_model", "*.v"))):
            text = open(model).read().replace("1ns/10ps", "1ns/1ps")
            f.write(re.sub(r"`ifndef SYNTHESIS\n.*?`endif\n", "", text, flags=re.S) if "sram_model" in model else text)      # it stops at time 0
