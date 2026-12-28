"""The chip with a needle: any single bit that it stores can be turned over between two clocks. A changed copy of the Verilog, nothing in src/
is touched. The names of the registers come out of the Verilog itself."""

import hashlib
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz")]

import design  # noqa: E402
from lib.sim import _ports  # noqa: E402

TOP = "bruise_top"
INSIDE = {                                                      # module -> where it is in the chip
    "project": [""], "braavos_bit_engine": [f"g_eng[{e}].u_eng." for e in range(4)], "braavos_byte_engine": ["u_be."],
    "braavos_crc": ["u_crc0.", "u_crc1."], "braavos_host_spi": ["u_host."],
    "braavos_store": [f"g_store[{e}].u_store." for e in range(4)],
    "braavos_fifo": ["u_h2b.", "u_b2h."] + [f"g_eng[{e}].u_eng.u_{x}." for e in range(4) for x in ("txf", "rxf")],
}


def _source(name):
    f = next(f for f in design.CHIP if f.endswith(f"/{name}.v"))
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", open(f).read(), flags=re.S)


def registers(text):
    """[(name, bits, numbers of its words, or None)] of everything that is written on a clock edge"""
    written = set(re.findall(r"\b(\w+)\s*(?:\[[^;<]*?\])?\s*<=\s*[^;]*;", text))
    written |= {n for g in re.findall(r"\{([\w\s,]+)\}\s*<=", text) for n in re.split(r"[\s,]+", g) if n}
    out = []
    for m in re.finditer(r"\breg\s+(?:\[\s*(\d+)\s*:\s*0\s*\])?\s*(\w[^;()]*?)(?=;|,\s*(?:input|output)|\s*\n?\s*\);)", text):
        for n in m[2].split(","):
            p = re.fullmatch(r"\s*(\w+)\s*(?:\[\s*(\d+)\s*:\s*(\d+)\s*\])?\s*", n)
            if p and p[1] in written:
                out.append((p[1], int(m[1] or 0) + 1, range(int(p[2]), int(p[3]) + 1) if p[2] else None))
    missing = {n for n in written if re.search(rf"\breg\b[^;]*\b{n}\b", text)} - {n for n, _, _ in out}
    assert not missing, missing
    return out


def _spots():
    out = [(f"sram.mem[{i}]", 16) for i in range(512)]
    out += [(f"g_store[{e}].u_store.g_word[{w}].word", 16) for e in range(4) for w in range(32)]
    for module, places in INSIDE.items():
        for name, bits, words in registers(_source(module)):        # (a store's words are latches: not among them)
            out += [(p + name + (f"[{i}]" if words else ""), bits) for p in places for i in words or [0]]
    return out


SPOTS = _spots()                                                # [(name, bits)]
NUMBER = {n: i for i, (n, _) in enumerate(SPOTS)}


def files(others=(), top=design.TOP, chip="dut."):
    """The Verilog with the needle around `top`, whose chip to be pricked is at `chip`"""
    texts = {f: open(f).read() for f in list(design.CHIP) + list(others)}
    f = next(f for f in texts if f.endswith("braavos_store.v"))
    a, b = texts[f].index("      wire       gclk;"), texts[f].index("      assign mem[w] = word;")
    # the latches as registers: the same on every clock, and a test can write them
    texts[f] = texts[f][:a] + "      reg [15:0] word;\n      always @(posedge clk) if (we_q && waddr_q == w) word <= wdata_q;\n" + texts[f][b:]
    ports = _ports(list(texts), top)
    mine = "".join(f"    {i}: {chip}{n} <= {chip}{n} ^ mask[{b - 1}:0];\n" for i, (n, b) in enumerate(SPOTS))
    wrap = (f"module {TOP} (" + ", ".join(f"{way} wire [{w - 1}:0] {n}" for n, way, w in ports)
            + f", input wire put, input wire [15:0] where, input wire [15:0] mask);\n  {top} dut (" + ", ".join(f".{n}({n})" for n, _, _ in ports)
            + ");\n  always @(negedge clk) if (put) case (where)\n" + mine + "    default: ;\n  endcase\nendmodule\n")
    key = hashlib.sha256((wrap + "".join(texts.values())).encode()).hexdigest()[:20]
    folder = os.path.join(tempfile.gettempdir(), "verify-bruise", key)
    out = [os.path.join(folder, os.path.basename(f)) for f in texts] + [os.path.join(folder, TOP + ".v")]
    if not os.path.exists(out[-1]):
        os.makedirs(folder, exist_ok=True)
        for path, t in zip(out, list(texts.values()) + [wrap]):
            with open(path + ".new", "w") as g:
                g.write(t)
            os.replace(path + ".new", path)
    return out


def prick(sim, name, bit, clock):
    """This bit turns over in the middle of the clock that `clock` makes"""
    sim.where, sim.mask, sim.put = NUMBER[name], 1 << bit, 1
    clock()
    sim.put = 0
