"""What a bit-engine can be doing, as yes-or-no questions about its registers and inputs, written in the Verilog's own words.

`watched(src, dir)` makes a copy of the Verilog whose bit-engine shows the answers: as ports a0, a1, ... for a simulation of
the engine alone and for the proofs, and as lines in files under `log` for a simulation of the whole chip."""

import os
import re
import shutil

SITUATIONS = {
    # the program
    "running": "run", "instruction starts": "issue", "tick": "tick", "waiting between ticks": "dly_cnt != 0", "long delay": "dly_cnt > 7",
    "jmp": "issue && op == 0", "wait": "issue && op == 1", "out tsr": "issue && op == 2 && arg[5:4] == 0", "out 0/1": "issue && op == 2 && (arg[5:4] == 1 || arg[5:4] == 2)",
    "out reflex": "issue && op == 2 && arg[5:4] == 3", "in raw": "issue && op == 3 && !arg[5]", "in dec": "issue && op == 3 && arg[5]",
    "set": "issue && op == 4", "ld": "issue && op == 5", "pull": "issue && op == 6 && arg[7:4] == 0", "push": "issue && op == 6 && arg[7:4] == 1",
    "clr": "issue && op == 6 && arg[7:4] == 3", "mode": "issue && op == 6 && arg[7:4] == 5", "halt": "issue && op == 6 && arg[7:4] == 6",
    "side-set": "issue && ss != 0 && op != 0 && op != 5", "wait true": "issue && op == 1 && wait_true", "jump taken": "issue && op == 0 && jmp_taken",
    "end of the loop": "pc == cfg_wrap_top", "x is 0": "x_reg == 0", "y is 0": "y_reg == 0", "crc bit out": "tx_crc_v", "crc bit in": "rx_crc_v",
    # sending
    "tsr empty": "tx_cnt == 0", "tsr full": "tx_cnt == 16", "tx word waits": "!txf_empty", "tx queue full": "txf_full", "tx word taken": "txf_pop",
    "second half": "phase", "held bit is stuffed": "m_stuff", "stuffed bit due": "tx_run == stuff_n", "tx run over": "tx_run > stuff_n", "last bit out 1": "tx_last",
    "tx gap at its end": "tx_gap == 31", "tx gap known": "tx_timed", "tx gap counting": "tx_seen",
    # receiving
    "nothing received": "rx_cnt == 0", "word complete": "rx_cnt == rx_thr", "more than a word": "rx_cnt > 16", "count at its end": "rx_cnt == 31",
    "rx word waits": "!rxf_empty", "rx queue full": "rxf_full", "rx word stored": "rxf_push", "stuffed bit expected": "rx_run == stuff_n", "rx run over": "rx_run > stuff_n",
    "last bit in 1": "rx_last", "rx gap at its end": "rx_gap == 31", "rx gap known": "rx_timed", "rx gap counting": "rx_seen", "reflex slot fits": "issue && op == 3 && in_hit != 0",
    # flags
    "reflex flag": "rflx_hit", "collision flag": "coll", "error flag": "err", "irq flag": "irq_f", "doorbell": "doorbell",
    # settings
    "tx nrzi": "tx_code == 1", "tx manchester": "tx_code == 2", "rx nrzi": "rx_code == 1", "rx manchester": "rx_code == 2", "ones only": "ones_only",
    "stuffing on": "tx_stuff", "destuffing on": "rx_dstuf", "stuff after 1": "stuff_n == 1", "other manchester": "man_pol", "clock recovery": "dpll_en", "half a tick": "dpll_half",
    "autopull": "autopull", "autopush": "autopush", "tx lsb first": "tx_lsb", "rx lsb first": "rx_lsb", "pair of wires": "cfg_ss[2]", "open drain": "l_od != 0",
    "output inverted": "l_invo != 0", "input inverted": "l_invi != 0", "divider 0": "cfg_div_int == 0", "divider 1": "cfg_div_int == 1", "fraction": "cfg_div_frac != 0",
    "reflex slot on": "rf_ctl[0][7] || rf_ctl[1][7] || rf_ctl[2][7] || rf_ctl[3][7]", "word of 16 out": "tx_thr == 16", "word of 16 in": "rx_thr == 16",
    # what comes from outside
    "tick restarts": "run && resync", "edge moves the tick": "run && dpll_edge", "started": "do_start", "started while running": "do_start && run", "stopped": "do_stop && run",
    "flags written": "flags_w", "setting written while running": "run && csr_we && csr_addr != 12 && csr_addr != 14 && csr_addr != 0",
    "lanes written while running": "run && csr_we && csr_addr == 15", "tx word written": "txf_push", "rx word read": "rxf_pop",
    # the checksum in the engine, and undo
    "checksum bit out": "tx_sum_v", "checksum bit in": "rx_sum_v", "checksum wrong": "sum_bad", "jmp badsum": "issue && op == 0 && arg[3:0] == 12",
    "keep sent": "tx_keep", "keep received": "rx_keep", "undo sent": "tx_undo", "undo received": "rx_undo", "waited for data": "starved", "late flag": "late",
}
NAMES = list(SITUATIONS)
PORTS = (len(NAMES) + 31) // 32


def watched(src, folder, log=None):
    """Copies src to folder/src with a talkative bit-engine; returns folder/src."""
    out = os.path.join(folder, "src")
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(src, out)
    path = os.path.join(out, "braavos_bit_engine.v")
    text = open(path).read()
    extra = "\n" + "".join(f"  wire w{k}_ = {q};\n" for k, q in enumerate(SITUATIONS.values()))
    extra += f"  wire [{32 * PORTS - 1}:0] watched_ = {{{32 * PORTS - len(NAMES)}'d0, {', '.join(f'w{k}_' for k in reversed(range(len(NAMES))))}}};\n"
    if log is None:
        ports = "".join(f",\n    output wire [31:0] a{k}" for k in range(PORTS))
        text = re.sub(r"(output wire\s+tx_space)\s*\n\);", lambda m: m[1] + ports + "\n);", text, count=1)
        extra += "".join(f"  assign a{k} = watched_[{32 * k + 31}:{32 * k}];\n" for k in range(PORTS))
    else:
        extra += f"""  integer log_; reg [{32 * PORTS - 1}:0] before_; reg [2047:0] name_;
  initial begin $sformat(name_, "{log}/%m"); log_ = $fopen(name_, "w"); end
  always @(posedge clk) if (!rst && watched_ !== before_) begin $fwrite(log_, "%h\\n", watched_); before_ <= watched_; end
"""
    assert text.count("endmodule") == 1
    open(path, "w").write(text.replace("endmodule", extra + "\nendmodule"))
    return out


EFFECTS = {"lane_val <= lane_d_n": 4, "pc <= pc_n": 6, "rsr <= rsr_n": 16, "y_reg <= y_n": 8}


def breakable(src, folder):
    """Copies src to folder/src with a bit-engine that goes wrong in one pair of situations and nowhere else: while literals
    fa and fb (see hunt.text) are both true and fe is 1 to 4, the lowest bit of a register turns over: pins, program counter,
    shift register for receiving, counter y."""
    out = watched(src, folder)
    path = os.path.join(out, "braavos_bit_engine.v")
    text = open(path).read()
    text = re.sub(r"(output wire\s+\[31:0\] a0)", r"input wire [7:0] fa, input wire [7:0] fb, input wire [2:0] fe,\n    \1", text, count=1)
    for k, (line, width) in enumerate(EFFECTS.items()):
        assert text.count(line + ";") == 1, line
        text = text.replace(line + ";", f"{line} ^ {{{width - 1}'d0, wrong_ && fe == {k + 1}}};")
    both = f"  wire [{2 * len(NAMES) - 1}:0] literals_ = {{~watched_[{len(NAMES) - 1}:0], watched_[{len(NAMES) - 1}:0]}};\n"
    text = text.replace("endmodule", both + "  assign wrong_ = literals_[fa] && literals_[fb];\nendmodule", 1)
    text = re.sub(r"(\n\);\n)", r"\1  wire wrong_;\n", text, count=1)
    open(path, "w").write(text)
    return out
