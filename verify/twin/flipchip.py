"""The chip with a way to turn over one stored bit: a copy of the Verilog in which every register listens to
`flip_top`. Nothing is added to src/. `build(src, work)` returns (files, [(block, register, word, bits)])."""

import os
import re

TOP = "tt_um_lucasew0_braavos"
FILES = ["braavos_bit_engine.v", "braavos_byte_engine.v", "braavos_crc.v", "braavos_fifo.v", "braavos_host_spi.v",
         "braavos_store.v", "braavos_halfedge.v", "project.v"]
# every instance gets a number; the queues of engine k are 10 + 2 k and 11 + 2 k
NAMES = {0: "top", 9: "byte", 18: "host", 19: "crc0", 20: "crc1", 21: "to_byte", 22: "to_host"}
NAMES.update({1 + k: f"engine{k}" for k in range(4)} | {5 + k: f"store{k}" for k in range(4)})
NAMES.update({10 + 2 * k: f"engine{k}.tx" for k in range(4)} | {11 + 2 * k: f"engine{k}.rx" for k in range(4)})
KIND = {**{k: "braavos_fifo" for k in (*range(10, 18), 21, 22)}, **{k: "braavos_bit_engine" for k in range(1, 5)},
        **{k: "braavos_store" for k in range(5, 9)}, 0: "project", 9: "braavos_byte_engine", 18: "braavos_host_spi",
        19: "braavos_crc", 20: "braavos_crc"}
# the half-clock pin cells: three copies (data, output enable, output-only pins) for each of 16 lanes
for k in range(48):
    NAMES[40 + k] = f"engine{k // 12}.pin{k // 3 % 4}{('', '_e', '_b')[k % 3]}"
    KIND[40 + k] = "braavos_halfedge"


def registers(text):
    """[(name, bits, words or None, first word)] of what the file assigns with <="""
    text = re.sub(r"//.*|/\*.*?\*/", "", text)
    text = re.sub(r"\bfunction\b.*?\bendfunction\b", "", text, flags=re.S)
    clocked = set(re.findall(r"(?:^|[;:)]|\bbegin\b|\belse\b)\s*(\w+)\s*(?:\[[^=;]*?\])?\s*<=", text, flags=re.M))
    out = []
    for width, names in re.findall(r"^\s*reg\s*(?:\[(\d+):0\])?\s*([^;]*);", text, flags=re.M):
        for item in names.split(","):
            m = re.fullmatch(r"\s*(\w+)\s*(?:\[(\d+):(\d+)\])?\s*", item)
            if m and m[1] in clocked:
                out.append((m[1], int(width or 0) + 1, int(m[3]) - int(m[2]) + 1 if m[2] else None, int(m[2] or 0)))
    return out


def build(src, work):
    os.makedirs(work, exist_ok=True)
    regs, files = {}, []
    for f in FILES:
        text, kind = open(os.path.join(src, f)).read(), f[:-2]
        flat, code = [], ""
        for name, bits, words, first in registers(text):
            for w in range(words or 1):
                target = f"{name}[{first + w}]" if words else name
                spot = f"[flip_top.nth[{max(1, (bits - 1).bit_length()) - 1}:0]]" if bits > 1 else ""
                code += f"      {len(flat)}: {target}{spot} <= ~{target}{spot};\n"
                flat.append((target, bits))
        if kind == "braavos_store":
            # a program word is a latch: what is read is turned over instead, until the word is written again
            for w in range(32):
                flat.append((f"word {w}", 16))
            text = text.replace("  assign rdata = mem[raddr];", "  reg [4:0] f_w; reg [15:0] f_m = 0;\n  assign rdata = mem[raddr] ^ (raddr == f_w ? f_m : 16'd0);")
            text = text.replace("endmodule", "  always @(negedge clk) if (flip_top.on && flip_top.block == F && flip_top.what >= 3) begin\n"
                                "    f_w <= flip_top.what - 3; f_m <= 16'd1 << flip_top.nth; end else if (we_q && waddr_q == f_w) f_m <= 16'd0;\nendmodule", 1)
            assert len(flat) == 35
        regs[kind] = flat
        block = (f"\n  always @(negedge clk) if (flip_top.on && flip_top.block == F) case (flip_top.what)\n{code}      default: ;\n    endcase\n")
        if kind == "braavos_halfedge":          # `down` moves on the falling edge itself, so it is turned over on the rising one
            line = next(x for x in code.splitlines(True) if " down <=" in x)
            block = block.replace(line, "") + f"  always @(posedge clk) if (flip_top.on && flip_top.block == F && flip_top.what == {line.split(':')[0]}) down <= ~down;\n"
        text = text.replace("endmodule", block + "endmodule", 1)
        if kind == "project":
            text = text.replace(f"module {TOP} (", f"module {TOP} #(parameter F = 0) (")
            for a, b in (("braavos_host_spi u_host", 18), ("braavos_byte_engine u_be", 9), ("braavos_fifo u_h2b", 21), ("braavos_fifo u_b2h", 22),
                         ("braavos_bit_engine u_eng", "1 + ge"), ("braavos_store u_store", "5 + gs"), ("braavos_crc u_crc1", 20)):
                assert text.count(a) == 1, a
                text = text.replace(a, a.replace(" ", f" #(.F({b})) "))
            text = text.replace("braavos_crc #(.SEARCH(0)) u_crc0", "braavos_crc #(.SEARCH(0), .F(19)) u_crc0")
        else:
            text = re.sub(rf"module {kind}\s*(#\()?", lambda m: f"module {kind} #(parameter F = 0{', ' if m[1] else ') '}", text, count=1)
        text = text.replace("braavos_fifo u_txf", "braavos_fifo #(.F(8 + 2 * F)) u_txf").replace("braavos_fifo u_rxf", "braavos_fifo #(.F(9 + 2 * F)) u_rxf")
        for k, copy in enumerate(("u_half  ", "u_half_e", "u_half_b")):
            text = text.replace(f"braavos_halfedge {copy}", f"braavos_halfedge #(.F(40 + 12 * (F - 1) + 3 * gi + {k})) {copy}")
        files.append(os.path.join(work, f))
        open(files[-1], "w").write(text)
    files.append(os.path.join(work, "flip_top.v"))
    open(files[-1], "w").write(f"""module flip_top (
  input wire clk, input wire [7:0] ui_in, input wire [7:0] uio_in, input wire rst_n,
  input wire on, input wire [7:0] block, input wire [7:0] what, input wire [7:0] nth,
  output wire [7:0] uo_out, output wire [7:0] uio_out, output wire [7:0] uio_oe, output wire [1:0] differ);
  {TOP} chip (.clk(clk), .ui_in(ui_in), .uio_in(uio_in), .rst_n(rst_n), .ena(1'b1), .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe));
  assign differ = chip.tw_bad;
endmodule
""")
    files += [os.path.join(src, f) for f in ("braavos_feeder.v", "braavos_learn.v") if os.path.exists(os.path.join(src, f))]     # never turned over
    files.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../fuzz/sram_fast.v"))
    # rst itself resets the chip, as the pin would
    places = [(b, i, name, bits) for b, kind in KIND.items() for i, (name, bits) in enumerate(regs[kind]) if name not in ("rst", "rst_a")]
    return files, places
