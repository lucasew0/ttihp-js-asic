"""python silicon/faults.py NETLIST.v CELLS.lib WORK VECTORS... [--count 4088] [--seed 1]: how many stuck gate outputs do the checks notice?

NETLIST.v is the chip after synthesis, flat, in cells of CELLS.lib; VECTORS come from record.py. The netlist becomes a C++ program that
runs 512 chips at once, one bit of a 512-bit word each: the first is whole and is compared with the recorded Verilog on every clock,
each of the others has one cell output stuck at 0 or at 1. A fault counts as noticed when the host reads a wrong bit ("read": registers
and memory, "sign": the CRC units' numbers of the pins) or, for comparison, when any pin is wrong on any clock ("pin").
Needs a processor with AVX-512 and pyosys or yosys."""

import argparse
import collections
import json
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = "tt_um_lucasew0_braavos"
CHUNK = 64                                                      # gates that are worked out together, or left out if nothing they see has changed


def cells(liberty):
    """{cell: its function as text, or None}"""
    text, out = open(liberty).read(), {}
    for m in re.finditer(r'\n\s*cell\s*\(\s*"?(\w+)"?\s*\)\s*\{', text):
        i, depth = m.end(), 1
        while depth:
            depth += (text[i] == "{") - (text[i] == "}")
            i += 1
        f = re.search(r'\bfunction\s*:\s*"([^"]*)"', text[m.end():i])
        out[m.group(1)] = f and f.group(1)
    return out


def netlist(verilog, liberty, work):
    path = os.path.join(work, "net.json")
    script = f"read_liberty -lib {liberty}; read_verilog {verilog}; read_verilog -lib {HERE}/../../src/sram_bb.v; hierarchy -top {TOP}; write_json {path}"
    try:
        subprocess.run(["yosys", "-q", "-p", script], check=True)
    except FileNotFoundError:
        subprocess.run([sys.executable, "-c", "import sys, pyosys.libyosys as y\nd = y.Design()\nfor c in sys.argv[1].split('; '): d.run_pass(c)", script],
                       check=True, stdout=subprocess.DEVNULL)
    return json.load(open(path))["modules"][TOP]


class Circuit:
    def __init__(self, module, functions):
        self.gates, self.flops, self.ram = [], [], None          # gates: (function or "latch", output, {input: net})
        for _, c in sorted(module["cells"].items()):
            kind, pins = c["type"], c["connections"]
            if kind.startswith("RM_"):
                self.ram = pins
            elif "dfrbpq" in kind:
                self.flops.append([pins[p][0] for p in ("D", "Q", "CLK", "RESET_B")])
            elif "dlhq" in kind:
                self.gates.append(("latch", pins["Q"][0], {"D": pins["D"][0], "G": pins["GATE"][0]}))
            else:
                o = next(p for p in pins if c["port_directions"][p] == "output")
                self.gates.append((functions[kind], pins[o][0], {p: b[0] for p, b in pins.items() if p != o}))
        self.ports = {p: v["bits"] for p, v in module["ports"].items()}
        self.sort()
        self.number()

    def sort(self):
        """Every gate after those that it listens to; first the latches and what leads to them, which also work in the clock's high half."""
        drives, done, order = {g[1]: g for g in self.gates}, set(), []

        def visit(g):
            todo = [(g, iter(g[2].values()))]
            while todo:
                g, nets = todo[-1]
                for b in nets:
                    if b in drives and drives[b][1] not in done:
                        todo.append((drives[b], iter(drives[b][2].values())))
                        break
                else:
                    todo.pop()
                    if g[1] not in done:
                        done.add(g[1])
                        order.append(g)
        for g in [g for g in self.gates if g[0] == "latch"]:
            visit(g)
        self.high = len(order)
        for g in self.gates:
            visit(g)
        self.gates = order

    def number(self):
        """Nets in the order in which they are written, which is what a cache likes"""
        new = {}
        for _, q, _, _ in self.flops:
            new[q] = len(new)
        for g in self.gates:
            new[g[1]] = len(new)
        name = lambda b: new.setdefault(b, len(new)) if isinstance(b, int) else {"1": -1}.get(b, -2)
        self.flops = [[name(b) for b in f] for f in self.flops]
        self.gates = [(f, name(o), {p: name(b) for p, b in ins.items()}) for f, o, ins in self.gates]
        self.ports = {p: [name(b) for b in v] for p, v in self.ports.items()}
        self.ram = {p: [name(b) for b in v] for p, v in self.ram.items()}
        self.nets = len(new)
        assert {f[2] for f in self.flops} == set(self.ports["clk"]), "a flop with a clock of its own"

    def source(self):
        """The C++ program, but for faults.inc"""
        ref = lambda b: f"v[{b}]" if b >= 0 else ("ZERO", "ONE")[b]
        reads = collections.defaultdict(set)
        for k, g in enumerate(self.gates):
            for b in g[2].values():
                reads[b].add(k // CHUNK)

        def value(g):
            f, o, ins = g
            if f == "latch":
                return f"({ref(ins['G'])}&{ref(ins['D'])})|(~{ref(ins['G'])}&HELD({o}))"
            if f in ("0", "1"):
                return ref(int(f) - 2)
            return re.sub(r"[A-Z]\w*", lambda m: ref(ins[m.group()]), f).replace("!", "~").replace("*", "&").replace("+", "|")

        def table(name, rows):
            flat, starts = [], [0]
            for r in rows:
                flat += sorted(r)
                starts.append(len(flat))
            return f"static const int {name}_s[]={{{','.join(map(str, starts))}}},{name}_t[]={{{','.join(map(str, flat + [0]))}}};"
        near = lambda nets: set().union(*(reads[b] for b in nets))
        parts = [self.gates[k:k + CHUNK] for k in range(0, len(self.gates), CHUNK)]
        out = [f"static V v[{self.nets}],A[{self.nets}],B[{self.nets}];static const int NB={self.nets},NC={len(parts)},NF={len(self.flops)},HIGH={-(-self.high // CHUNK)};",
               "static V now[NB],was[NB];",                      # with -DSLOW: what each output should be, and what it should have been on the clock before
               "static inline V late(V x,int o){now[o]=x;return(x&(was[o]|A[o]))|(was[o]&B[o]);}"]
        for name, stuck in (("good", "{}"), ("bad", "FAULT(({}),{o})")):
            for k, part in enumerate(parts):
                out.append(f"static V {name}{k}(){{V h=ZERO,n;" + "".join(f"n={stuck.format(value(g) if name == 'bad' else value(g).replace('HELD', 'v').replace(f'v({g[1]})', f'v[{g[1]}]'), o=g[1])};h|=n^v[{g[1]}];v[{g[1]}]=n;" for g in part) + "return h;}")
            out.append(f"static V(*const {name}[])()={{{','.join(f'{name}{k}' for k in range(len(parts)))}}};")
        out.append(table("near_gate", [near([g[1] for g in part]) for part in parts]))
        out.append(table("near_flop", [near([f[1]]) for f in self.flops]))
        out.append(table("near_pin", [near(b for p in ("ui_in", "uio_in", "rst_n", "ena", "clk") for b in self.ports[p])]))
        out.append(table("near_ram", [near(self.ram["A_DOUT"])]))
        out.append(f"static const int flop[][4]={{{','.join('{' + ','.join(map(str, f)) + '}' for f in self.flops)}}};")
        for p in ("ui_in", "uio_in", "rst_n", "ena", "clk", "uo_out", "uio_out", "uio_oe"):
            out.append(f"static const int p_{p}[]={{{','.join(map(str, self.ports[p]))}}};")
        for p in ("A_ADDR", "A_DIN", "A_DOUT", "A_BM", "A_MEN", "A_WEN", "A_REN"):
            out.append(f"static const int {p}[]={{{','.join(map(str, self.ram[p]))}}};")
        return "\n".join(out)

    def sites(self):
        return [f[1] for f in self.flops] + [g[1] for g in self.gates if g[0] not in ("0", "1")]


def build(circuit, work, slow=False):
    path = os.path.join(work, "slow.cpp" if slow else "faults.cpp")
    head, tail = open(os.path.join(HERE, "faults.inc")).read().split("// CIRCUIT\n")
    with open(path, "w") as f:
        f.write(head + circuit.source() + "\n" + tail)
    exe = os.path.join(work, "slow" if slow else "faults")
    subprocess.run(["g++", "-std=c++17", "-O1", "-march=native", "-w", *(["-DSLOW"] if slow else []), "-o", exe, path], check=True)
    return exe


def play(exe, vectors, faults, work, jobs, seed=0, pins=0):
    """[(net, value, clock on which a pin was wrong, a read, a sign, further kinds)]; -1 for never. Neighbours share a run, which makes it faster."""
    faults, running, out = sorted(faults), [], []
    passes = [faults[i:i + 511] for i in range(0, len(faults), 511)]
    for k in range(min(jobs, len(passes))):
        name = os.path.join(work, f"part{k}")
        with open(name, "w") as f:
            f.writelines(f"{net} {value}\n" for p in passes[k::jobs] for net, value in p)
        running.append((name, subprocess.Popen([exe, vectors, name, name + ".out", str(seed), str(pins)], stderr=subprocess.PIPE, text=True)))
    for name, p in running:
        said = p.communicate()[1]
        if said or p.returncode:
            raise RuntimeError(f"{vectors}: {said}")
        out += [tuple(map(int, line.split())) for line in open(name + ".out")]
    return out


def main():
    a = argparse.ArgumentParser()
    for x in ("netlist", "cells", "work"):
        a.add_argument(x)
    a.add_argument("vectors", nargs="+")
    a.add_argument("--count", type=int, default=4088)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--slow", action="store_true", help="outputs that change one clock too late, instead of stuck ones")
    a.add_argument("--jobs", type=int, default=os.cpu_count())
    a = a.parse_args()
    os.makedirs(a.work, exist_ok=True)
    circuit = Circuit(netlist(a.netlist, a.cells, a.work), cells(a.cells))
    exe = build(circuit, a.work, a.slow)
    sites = [(net, value) for net in circuit.sites() for value in (0, 1)]
    seen = {f: set() for f in random.Random(a.seed).sample(sites, min(a.count, len(sites)))}
    print(f"{len(seen)} of {len(sites)} faults")
    for v in a.vectors:
        left = [f for f, how in seen.items() if not {"pin", "read"} <= how]
        for net, value, *when in play(exe, v, left, a.work, a.jobs) if left else ():
            seen[net, value] |= {how for how, t in zip(("pin", "read", "sign"), when) if t >= 0}
        count = lambda *how: sum(bool(s & set(how)) for s in seen.values())
        print(f"{os.path.basename(v)}: read {count('read')}, with the numbers of the pins {count('read', 'sign')}, every pin watched {count('pin')}", flush=True)


if __name__ == "__main__":
    main()
