"""Two things at once must do what they do one after the other. Proved for every state of a block.

When the host or the byte-engine writes a register on the very clock on which an engine executes an instruction, the result has to be the one of
"first the instruction, then the write" or of "first the write, then the instruction", in every register alike. Hardware written in Bluespec is
like that by construction (one rule at a time; Hoe and Arvind); Verilog is not, and nobody notices the clock on which it goes wrong.

No expected results are written down and no model is used: the block is compared with itself.

  both      one clock with the instruction and the write
  after     one clock with the instruction, and then the write alone
  before    the write alone, and then one clock with the instruction

`alone` makes the write alone out of the same Verilog: a clock on which the block has no work of its own."""

import functools
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz"), os.path.join(HERE, "..", "order")]

import z3  # noqa: E402

from design import CHIP  # noqa: E402
from lib.rtl import Rtl  # noqa: E402

FILES = {"engine": ("braavos_bit_engine", ["braavos_bit_engine.v", "braavos_fifo.v", "braavos_halfedge.v"]), "crc": ("braavos_crc", ["braavos_crc.v"]),
         "queue": ("braavos_fifo", ["braavos_fifo.v"])}
OPS = "JMP WAIT OUT IN SET LD CTL -".split()


@functools.lru_cache(None)
def block(name, files=tuple(CHIP)):
    top, mine = FILES[name]
    return Rtl([f for m in mine for f in files if os.path.basename(f) == m], top)


def put(r, values, terms):
    """The terms with these inputs and registers put in, all at once"""
    pairs = [(r.inputs.get(n, r.state.get(n)), z3.BitVecVal(v, r.inputs.get(n, r.state.get(n)).size()) if isinstance(v, int) else v)
             for n, v in values.items()]
    assert all(a.size() == b.size() for a, b in pairs)
    old, new = ((z3.Ast * len(pairs))(*[p[k].as_ast() for p in pairs]) for k in (0, 1))         # z3.substitute, its checks made once
    ctx = z3.main_ctx()
    return {n: z3.BitVecRef(z3.Z3_substitute(ctx.ref(), t.as_ast(), len(pairs), old, new), ctx) for n, t in terms.items()}


def alone(r, state, quiet, event, off, idle):
    """The event alone, on `state`. `quiet` keeps the block from doing anything of its own on this clock. What the clock with the event leaves
    otherwise than the clock without it is what the event does. `idle`: (condition, registers) that time itself sets on an idle clock."""
    regs = list(state)
    still = {**state, **quiet}
    with_, without = (put(r, {**still, **x}, {n: r.next[n] for n in regs}) for x in ({**off, **event}, off))
    return {n: z3.If(with_[n] != without[n], with_[n], z3.If(idle, without[n], state[n]) if n in IDLE else state[n]) for n in regs}


def ask(facts):
    """A model of the facts, or None if there is none"""
    s = z3.Solver()
    s.set("timeout", 100_000)
    s.add(*facts)
    v = s.check()
    assert v != z3.unknown, "no answer in time"
    return s.model() if v == z3.sat else None


IDLE = {"div_cnt", "frac_acc"}                              # the divider of an engine that stands goes to its first value by itself
EVENTS = {"write": "csr_we", "take": "csr_re", "start": "g_start", "stop": "g_stop"}
OFF = {**{n: 0 for n in EVENTS.values()}, "rst": 0}
TOLD = ("tx_crc_v", "tx_crc_bit", "rx_crc_v", "rx_crc_bit", "crc_init_tx", "crc_init_rx")   # what an instruction tells the checksum units


def orders(events):
    """Every order of the instruction and the events. A start or stop meets a write that was made one clock after it, by the other of the two that
    can write (one alone needs several clocks from write to write), and neither of them can know on that clock what the other has just done."""
    return itertools.permutations(["instruction", *events])


def engine(op, events, files=tuple(CHIP), known=(), want=orders):
    """The bit-engine with both its queues, on a clock on which it executes an instruction of kind `op` (None: it stands) while `events` come from
    outside. None: from every state the result is that of one of the orders. Else an example. `known`: facts that exclude what is known."""
    r = block("engine", files)
    i, s = r.inputs, r.state
    regs = [n for n in r.next if not n.startswith("$")]
    here = {**OFF, **{EVENTS[e]: 1 for e in events}}
    facts = [z3.ULE(s["u_txf.cnt"], 4), z3.ULE(s["u_rxf.cnt"], 4), *(k(r) for k in known)]
    if op is None:
        facts.append(s["run"] == 0)
    else:
        facts += [s["run"] == 1, s["dly_cnt"] == 0, z3.Extract(15, 13, i["instr"]) == OPS.index(op)]
        if op != "WAIT":                                    # it looks at every clock, the others only when the divider says so
            facts.append(z3.ULE(s["div_cnt"], 1))
    both = put(r, here, {n: r.next[n] for n in regs} | {n: r.outputs[n] for n in TOLD + ("csr_rdata",)})

    def walk(order):
        at, seen = {n: s[n] for n in regs}, {}
        for p in order:
            if p == "instruction":
                seen.update(put(r, {**at, **OFF}, {n: r.outputs[n] for n in TOLD}))
                at = put(r, {**at, **OFF}, {n: r.next[n] for n in regs})
            else:
                if p == "take":
                    seen.update(put(r, {**at, **OFF, "csr_re": 1}, {"csr_rdata": r.outputs["csr_rdata"]}))
                quiet = {"dly_cnt": 1, "div_cnt": 9, "lane_d": put(r, {"rst": 0}, {"": r.next["lane_d"]})[""]}        # in a delay, far from a tick, no edge to follow
                at = alone(r, at, quiet, {EVENTS[p]: 1}, OFF, at["run"] == 0)
        return at | seen

    def wrong(end):
        for n in end:
            if ".u_half." in n:             # half-clock chip: how far the pin has followed its lane, which is time as well
                continue
            if n in IDLE:
                yield n, z3.And(both["run"] == 1, both[n] != end[n])
            elif n in TOLD and n.endswith("_bit"):
                yield n, z3.And(both[n[:-3] + "v"] == 1, both[n] != end[n])
            else:
                yield n, both[n] != end[n]
    ends = {" > ".join(o): dict(wrong(walk(o))) for o in want(events)}
    m = ask(facts + [z3.Or(*w.values()) for w in ends.values()])
    if m is None:
        return None
    show = {n: m.eval(i[n], True).as_long() for n in ("instr", "csr_addr", "csr_wdata")}
    return show | {o: [(n, str(m.eval(both[n], True))) for n, x in w.items() if z3.is_true(m.eval(x, True))] for o, w in ends.items()}


# The checksum units

def crc(files=tuple(CHIP)):
    """Its own work (a bit from an engine, a bit of a fed byte, a place of the search) and a write or read of any of its registers, as above"""
    r = block("crc", files)
    i, s = r.inputs, r.state
    regs = [n for n in r.next if not n.startswith("$")]
    off, event = {"rst": 0, "csr_we": 0}, {"csr_we": 1}
    still = {"tap_v": 0, "tap_ini": 0, "feed_cnt": 0, **({"left": 0} if "left" in s else {}), **{n: 0 for n in ("tx_v", "rx_v", "init_tx", "init_rx")}}

    def write(at):
        end = alone(r, at, still, event, off, z3.BoolVal(False))
        # `left` is 0 on a quiet clock, so a write that sets it to 0 shows only with a search that has just arrived
        if "left" in s:
            w = put(r, {**at, **still, "left": 5, "init": at["crc"], **off, **event}, {"left": r.next["left"]})["left"]
            end["left"] = z3.If(w != 5, w, end["left"])
        for n in ("tap_v", "tap_bit", "tap_ini"):           # these are on their way from the engine, a write does not touch them
            end[n] = at[n]
        return end
    both = put(r, {**off, **event}, {n: r.next[n] for n in regs})
    work = lambda at: put(r, {**at, **off}, {n: r.next[n] for n in regs})
    ends = [write(work(s)), work(write(s))]
    m = ask([i["rst"] == 0, *(z3.Or(*[both[n] != e[n] for n in regs if n != "tap_bit"], z3.And(both["tap_v"] == 1, both["tap_bit"] != e["tap_bit"])) for e in ends)])
    return m and {"csr_addr": m.eval(i["csr_addr"], True).as_long(), "csr_wdata": m.eval(i["csr_wdata"], True).as_long(),
                  "ends": [[n for n in regs if not z3.is_true(m.eval(both[n] == e[n], True))] for e in ends]}


# The byte-engine takes several clocks for an instruction, so here it is run, for every state, and the host writes G_CTRL on one of these clocks

FETCH, EXEC, MEM = 0, 2, 3
KEPT = ["pc", "fz", "fc", "fn", "state", "bus_req", "halted", "hlt"] + [f"r_{k}_" for k in range(1, 8)]
LAST = 11                               # on this clock everything that an instruction does is done and the byte-engine stands or waits for the next one
END = 16


@functools.lru_cache(None)
def top(files=tuple(CHIP)):
    here = [os.path.join(os.path.dirname(CHIP[0]), "sram_bb.v") if os.path.basename(f) == "sram_fast.v" else f for f in files]
    return Rtl(here, "tt_um_lucasew0_braavos", cut=["braavos_bit_engine", "braavos_fifo", "braavos_crc", "braavos_host_spi", "braavos_store",
                                                    "RM_IHPSG13_1P_512x16_c2_bm_bist"])


@functools.lru_cache(None)
def matters(r):
    """The registers that the byte-engine can feel at all, the pins and the engines left out"""
    names = {v.decl().name(): n for n, v in r.state.items()}
    seen, todo = set(), ["be_run", *(n for n in r.next if n.startswith("u_be."))]
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        done, stack = set(), [r.next[n]]
        while stack:
            t = stack.pop()
            if t.get_id() in done:
                continue
            done.add(t.get_id())
            if z3.is_const(t) and t.decl().name() in names:
                todo.append(names[t.decl().name()])
            stack += t.children()
    return sorted(seen)


CALM = []                               # further registers that are 0 at the start; only for the controls, which need no more than one example


@functools.lru_cache(50)
def run(r, op, value, written, granted):
    """One instruction of kind `op` from any state, with `value` written to G_CTRL on clock `written`; the instruction can be fetched from clock
    `granted` on, the next one not at all (the host reads CHIP_ID all the time). -> what the byte-engine is at the end"""
    word, data = z3.BitVec("word", 12), z3.BitVec("data", 16)
    be = lambda at, n: at["u_be." + n]
    at = dict(r.state) | {"be_run": z3.BitVecVal(1, 1), "u_be.state": z3.BitVecVal(FETCH, r.state["u_be.state"].size())}
    for n in ("rst", "rst_a", "be_rst_req", "u_be.halted", "u_be.hlt", "u_be.bus_we", "rd_by_be1", *CALM):      # (what is proved of these: granted/world.py; loads of the host may be on their way)
        if n in at:
            at[n] = z3.BitVecVal(0, at[n].size())
    at["u_be.bus_req"], at["u_be.bus_addr"] = z3.BitVecVal(1, 1), z3.ZeroExt(7, at["u_be.pc"])
    fetched, begun, own, did, regs = z3.BoolVal(False), z3.BoolVal(False), z3.BoolVal(False), z3.BitVecVal(0, 2), matters(r)
    for t in range(END):
        if t == written:
            host = {"u_host.bus_req": 1, "u_host.bus_we": 1, "u_host.bus_addr": 0x8080, "u_host.bus_wdata": value}
        else:
            hold = z3.And(be(at, "state") == FETCH, z3.Or(fetched, t < granted))
            host = {"u_host.bus_req": z3.If(hold, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1)), "u_host.bus_we": 0, "u_host.bus_addr": 0x8081, "u_host.bus_wdata": 0}
        free = t != written
        fetched = z3.simplify(z3.Or(fetched, z3.And(be(at, "state") == FETCH, be(at, "bus_req") == 1, z3.BoolVal(free and t >= granted), at["be_rst_req"] == 0)))
        did = z3.simplify(did + z3.If(z3.And(be(at, "state") == MEM, be(at, "bus_req") == 1, z3.BoolVal(free)), z3.BitVecVal(1, 2), z3.BitVecVal(0, 2)))
        begun = z3.simplify(z3.Or(begun, be(at, "state") == EXEC))              # what is read from now on is data, no longer the instruction
        now = {"rst_n": 1, "sram.A_DOUT": z3.If(begun, data, z3.Concat(z3.BitVecVal(op, 4), word)), "u_host.bus_spec": 0, "u_h2b.empty": 0}
        addr, bits = be(at, "bus_addr"), z3.Extract(9, 8, be(at, "bus_wdata"))
        reg, top2 = z3.Extract(7, 0, addr), z3.Extract(15, 14, addr)            # the unused addresses from 0xC000 read like the registers
        own = z3.simplify(z3.Or(own, z3.And(z3.BoolVal(free), be(at, "state") == MEM, z3.If(
            be(at, "bus_we") == 1, z3.And(top2 == 2, reg == 0x80, bits != 0), z3.And(z3.UGE(top2, 2), z3.Or(reg == 0x80, reg == 0xB3))))))
        at = {n: z3.simplify(v) for n, v in put(r, {**at, **host, **now}, {n: r.next[n] for n in regs}).items()}
        at["timer"] = r.state["timer"]                      # it stands still here, or a program that reads it would see which came first
    return own, {"run": at["be_run"], "did": did} | {n: be(at, n) for n in KEPT if "u_be." + n in at}


def meeting(op, written, value, files=tuple(CHIP), itself=False):
    """G_CTRL written on clock `written` of an instruction of kind `op`: is it as if it had been written before the instruction, or after it, with
    all the time in the world between them? None: yes, for every state. Else an example."""
    r = top(files)
    word = z3.BitVec("word", 12)
    facts = [z3.Extract(5, 5, word) == 1] if op == 11 else []           # WAITEV: something it waits for is there
    own, x = run(r, op, value, written, 0)
    if not itself:                      # a program that starts or stops the byte-engine, which is itself, or reads whether it runs, is another matter
        facts.append(z3.Not(own))
    ends = {"before": run(r, op, value, 0, 6)[1], "after": run(r, op, value, LAST, 0)[1]}
    if value & 0x400:                   # a reset can also come instead of an instruction that has not done anything yet
        ends["instead"] = run(r, op, value, 0, END)[1]
    m = ask(facts + [z3.Or(*[x[n] != e[n] for n in x]) for e in ends.values()])
    if m is None:
        return None
    ev = lambda v: m.eval(v, True).as_long()
    return {"instruction": hex(op << 12 | ev(word)), "written": hex(value), "is": {n: ev(v) for n, v in x.items() if not n.startswith("r_")},
            **{name: [n for n in x if ev(x[n]) != ev(e[n])] for name, e in ends.items()}}


PLANTS = {                              # each breaks the rule on one clock and nothing else
    "the stop is lost if the engine pulls": ("engine", "braavos_bit_engine.v", "end else if (do_stop) begin", "end else if (do_stop && !txf_pop) begin"),
    "a flag is cleared, another one is lost": ("engine", "braavos_bit_engine.v", "err <= err_n;", "err <= flags_w ? err & ~csr_wdata[2] : err_n;"),
    "the write of one lane stops the count": ("engine", "braavos_bit_engine.v", "x_reg <= x_n;", "x_reg <= (csr_we && csr_addr == 5'd15) ? x_reg : x_n;"),
    "a word comes while another goes": ("engine", "braavos_fifo.v", "cnt <= cnt + {2'b00, do_push} - {2'b00, do_pop};",
                                        "cnt <= do_pop ? cnt - 3'd1 : cnt + {2'b00, do_push};"),
    "a new polynomial swallows a bit": ("crc", "braavos_crc.v", "else if (tap_v || feed_go || search)", "else if ((tap_v && !csr_we) || feed_go || search)"),
    "half of the checksum is written": ("crc", "braavos_crc.v", "3'd5: begin crc[15:0] <= csr_wdata;", "3'd5: begin crc <= {crc[31:16], csr_wdata};"),
    "a reset is lost while it loads": ("byte", "project.v", "be_rst_req <= b_wdata[10];", "be_rst_req <= b_wdata[10] && !rd1;"),
    "a stop cuts a load off": ("byte", "braavos_byte_engine.v", "          if (bus_gnt) begin\n            bus_req <= 1'b0;\n            state   <= bus_we",
                                "          if (!run) begin bus_req <= 1'b0; state <= S_FETCH; end else if (bus_gnt) begin\n            bus_req <= 1'b0;\n"
                                "            state   <= bus_we"),
}


def files_with(*texts):
    from order import changed
    out = {}
    for t in texts:
        for f, pairs in t.items():
            out[f] = out.get(f, []) + pairs
    return tuple(changed(out))


if __name__ == "__main__":
    import time
    for ev in (["write"], ["take"], ["start"], ["stop"], ["start", "write"], ["stop", "write"], ["start", "take"], ["stop", "take"], ["start", "stop"]):
        for op in OPS + [None]:
            t = time.time()
            print("+".join(ev), op, engine(op, ev) or "one after the other", round(time.time() - t, 1), flush=True)
