"""Proofs about the top level: its wiring agrees with model.chip.Glue, and two promises about the pins."""

import os

import z3

from lib import pins
from lib.prove import Counterexample, Undecided, check_paths, valid
from lib.sym import Sym, pick
from model import chip as C
from model.engine import bit

FILES = ["project.v", "braavos_bit_engine.v", "braavos_fifo.v", "braavos_byte_engine.v", "braavos_crc.v", "braavos_feeder.v", "braavos_learn.v",
         "braavos_host_spi.v", "braavos_store.v", "sram_bb.v"]
MEMORIES = ["braavos_store", "RM_IHPSG13_1P_512x16_c2_bm_bist"]
BLOCKS = ["braavos_bit_engine", "braavos_fifo", "braavos_byte_engine", "braavos_crc", "braavos_host_spi", "braavos_feeder"]
TOP = "tt_um_lucasew0_braavos"

REGS = dict(ui1="ui_s1", ui2="ui_s2", uio1="uio_s1", uio2="uio_s2", byte_run="be_run", byte_reset="be_rst_req",
            g_start="g_start", g_stop="g_stop", host_irq="host_irq", timer="timer", ram_on="sram_men",
            ram_write="sram_wen", ram_addr="sram_addr", ram_data="sram_din", store_addr="bank_raddr",
            from_store="rd_bank1", read1="rd1", read2="rd2", from_ram1="rd_sram1", from_ram2="rd_sram2",
            ui_early="ui_h1", uio_early="uio_h1", ui_early2="ui_h2", uio_early2="uio_h2", twin_on="tw_on", twin_hold="tw_hold", twin_new="tw_new", twin_differ="tw_bad",
            twin_read="tw_rd", twin_reading="tw_rd_on",
            by_byte1="rd_by_be1", by_byte2="rd_by_be2", by_feeder1="rd_by_f1", by_feeder2="rd_by_f2", value1="rd_q1", value2="rd_q2")

_cache = {}


def load(src, cut, shows="second"):
    if (src, len(cut), shows) not in _cache:
        here = [f for f in FILES if os.path.exists(os.path.join(src, f))]
        _cache[src, len(cut), shows] = (pins.chip(src, here, TOP, cut) if "braavos_bit_engine" in cut               # else the whole chip
                                        else pins.load(src, here, TOP, cut, shows=shows))
    return _cache[src, len(cut), shows]


def shown(output):
    """The pins that the engines drive: uio_out, uio_oe, uo[5:0]. output: name -> term"""
    uo = output("uo_out")
    return output("uio_out"), output("uio_oe"), uo & 63 if isinstance(uo, Sym) else z3.Extract(5, 0, uo)


def after(r, t):
    """A term over the state, one clock later"""
    return z3.substitute(t, *((r.state[n], r.next[n]) for n in r.state))


class Port:
    pass


def glue(src, lo, hi):
    """Every pin of every block, every register of the top level; blocks answer with anything at all.
    Register addresses lo..hi, to split the work."""
    r = load(src, BLOCKS + MEMORIES)
    i, o = {n: Sym(v) for n, v in r.inputs.items()}, r.outputs
    eng = lambda k, p: i[f"g_eng_{k}_.u_eng.{p}"]
    ca = lambda n: z3.Extract(7, 0, r.inputs[n])
    addr = z3.If(r.inputs["u_host.bus_req"] == 1, ca("u_host.bus_addr"), z3.If(r.inputs["u_be.bus_req"] == 1, ca("u_be.bus_addr"), ca("u_feed.bus_addr")))
    fed = r.inputs["u_feed.bus_addr"]           # what the feeder promises (feeder: only clocks nobody wants, prove/feeder.py)
    queue = z3.And(fed & 0xFF9E == 0x800C)
    assume = [z3.Implies(r.inputs["u_feed.look_req"] == 1, z3.And(r.outputs["u_feed.bus_free"] == 1, r.inputs["u_feed.bus_req"] == 0)),
              z3.Implies(r.inputs["u_feed.bus_req"] == 1, r.outputs["u_feed.bus_free"] == 1), z3.Or(z3.ULE(fed, 511), queue),
              r.state["rst"] == 0, z3.UGE(addr, lo), z3.ULE(addr, hi)] + [t for k in range(4) for t in pins.parts(r.inputs, f"g_eng_{k}_.u_eng.")]

    class Blocks:
        engine_read = staticmethod(lambda k, a: C.choose([eng(x, "csr_rdata") for x in range(4)], k))
        running = staticmethod(lambda: sum(eng(k, "running") << k for k in range(4)))
        crc_read = staticmethod(lambda k, a: i[f"u_crc{k}.csr_rdata"])
        mailbox_head = staticmethod(lambda by_host: pick(by_host, i["u_b2h.rdata"], i["u_h2b.rdata"]))
        mailbox_levels = staticmethod(lambda: (i["u_h2b.level"], i["u_b2h.level"]))
        feeder_read = staticmethod(lambda a: i["u_feed.csr_rdata"])
        byte_pc = staticmethod(lambda: i["u_be.pc_o"])
    for f in ("u_h2b", "u_b2h"):
        assume.append((r.inputs[f + ".empty"] == 1) == (r.inputs[f + ".level"] == 0))

    ahead = "sram_by_be" in r.state         # the chip keeps twice who asked: the same whenever the memory is written
    stray = lambda at: z3.If(at["sram_wen"] == 1, at["sram_by_be"] ^ at["rd_by_be1"], z3.BitVecVal(0, 1))
    assume += [stray(r.state) == 0] if ahead else []

    def run():
        g = C.Glue(**{f: Sym(r.state[v]) for f, v in REGS.items()},
                   pinsel=[Sym(r.state[f"pinsel_{p}_"]) for p in range(C.PINS)],
                   guard=[Sym(r.state[f"grd_{k}_"]) for k in range(4)], guard_lanes=[Sym(r.state[f"grd_l_{k}_"]) for k in range(4)],
                   guard_on=[bit(Sym(r.state["grd_on"]), k) for k in range(4)], guard_go=[bit(Sym(r.state["grd_go"]), k) for k in range(4)],
                   twin_why=[Sym(r.state[f"tw_why_{p}_"]) for p in range(2)])
        host, byte = Port(), Port()
        for f, v in (("req", "bus_req"), ("we", "bus_we"), ("addr", "bus_addr"), ("data", "bus_wdata")):
            setattr(host, f, i["u_host." + v])
            setattr(byte, f, i["u_be." + v])
        host.spec = i["u_host.bus_spec"]
        g.pins = shown(lambda n: Sym(r.outputs[n]))
        _, _, uo = g.drive([eng(k, "lane_out") for k in range(4)], [eng(k, "lane_oe") & (g.held(k) ^ 15) for k in range(4)])
        b = g.bus(host, byte, [i["u_feed." + n] for n in ("bus_req", "bus_we", "bus_addr", "bus_wdata", "look_req", "look_addr")])
        a, wr, rd = b.addr & 255, b.writes_register(), b.reads_register()
        is_ = lambda x, y: pick(x == y, 1, 0)
        data = g.read_data(i["sram.A_DOUT"])
        any_ = lambda name: pick(sum(eng(k, name) << k for k in range(4)) != 0, 1, 0)
        events = (sum(eng(k, "rx_avail") << k for k in range(4)) | (any_("tx_space") << 4)
                  | ((i["u_h2b.empty"] ^ 1) << 5) | ((any_("irq") | i["u_feed.done"] | pick(g.twin_differ != 0, 1, 0)) << 6) | (is_(g.timer, 0xFFFF) << 7))
        box = is_(a, C.MAILBOX)
        out_pairs = [
            ("uo_out", g.pins[2] | (g.host_irq << 6) | (i["u_host.miso"] << 7), o["uo_out"]),
            ("host sck", bit(g.ui2, 7), o["u_host.sck"]), ("host csn", bit(g.ui2, 6), o["u_host.csn"]),
            ("host mosi", bit(g.ui2, 5), o["u_host.mosi"]),
            ("host valid", g.read2 & ((g.by_byte2 | g.by_feeder2) ^ 1), o["u_host.bus_rvalid"]), ("host data", data, o["u_host.bus_rdata"]),
            ("byte valid", g.read2 & g.by_byte2, o["u_be.bus_rvalid"]), ("byte data", data, o["u_be.bus_rdata"]),
            ("feeder valid", g.read2 & g.by_feeder2, o["u_feed.bus_rvalid"]), ("feeder data", data, o["u_feed.bus_rdata"]),
            ("feeder free", (host.req | byte.req) ^ 1, o["u_feed.bus_free"]),
            ("feeder look free", (host.req | byte.req) ^ 1, o["u_feed.look_free"]),
            ("feeder space", sum(eng(k, "tx_space") << k for k in range(4)), o["u_feed.tx_space"]),
            ("feeder avail", sum(eng(k, "rx_avail") << k for k in range(4)), o["u_feed.rx_avail"]),
            ("feeder we", wr & is_(a >> 4, C.FEEDER >> 4), o["u_feed.csr_we"]), ("feeder reg", a & 15, o["u_feed.csr_addr"]),
            ("feeder wdata", b.data, o["u_feed.csr_wdata"]), ("feeder heads", sum(eng(k, "rx_head") << 9 * k for k in range(4)), o["u_feed.rx_head"]),
            *((f"feeder {n}", sum(eng(k, n) << w * k for k in range(4)), o[f"u_feed.{n}"]) for n, w in
              (("tx_keep", 1), ("rx_keep", 1), ("tx_undo", 1), ("rx_undo", 1), ("tx_level", 3), ("rx_level", 3))),
            ("byte grant", byte.req & (host.req ^ 1), o["u_be.bus_gnt"]), ("byte run", g.byte_run, o["u_be.run"]),
            ("byte reset", g.byte_reset, o["u_be.rst"]), ("events", events, o["u_be.events"]),
            ("to_byte push", wr & box & b.by_host, o["u_h2b.push"]), ("to_byte pop", rd & box & (b.by_host ^ 1), o["u_h2b.pop"]),
            ("to_host push", wr & box & (b.by_host ^ 1), o["u_b2h.push"]), ("to_host pop", rd & box & b.by_host, o["u_b2h.pop"]),
            ("to_byte data", b.data, o["u_h2b.wdata"]), ("to_host data", b.data, o["u_b2h.wdata"]),
            *((f"{f} never emptied", 0, o[f"{f}.clear"]) for f in ("u_h2b", "u_b2h") if f"{f}.clear" in o),
            ("ram delay", 1, o["sram.A_DLY"]),                  # the maker's rule
            *((f"{x} not reset", 0, o[f"{x}.rst"]) for x in ("u_host", "u_feed", "u_crc0", "u_crc1", "u_h2b", "u_b2h")),
            *((n, v, o[p]) for n, v, p in (("someone else writes the ram", g.ram_write & (g.by_byte1 ^ 1), "u_be.host_we"),
                                           ("where", g.ram_addr, "u_be.host_wa")) if p in o),
            *((n, i["clk"], v) for n, v in o.items() if n.endswith(".clk") or n == "sram.A_CLK"),
            ("ram on", g.ram_on, o["sram.A_MEN"]), ("ram write", g.ram_write, o["sram.A_WEN"]),
            ("ram read", g.ram_write ^ 1, o["sram.A_REN"]), ("ram addr", g.ram_addr, o["sram.A_ADDR"]),
            ("ram data", g.ram_data, o["sram.A_DIN"]), ("ram mask", 0xFFFF, o["sram.A_BM"]), ("ram bist", 0, o["sram.A_BIST_EN"])]
        for k in range(4):
            e, at = f"g_eng_{k}_.u_eng.", g.answers_to(k)
            mine = is_(a >> 5, at)
            running = eng(k, "running")
            out_pairs += [
                (e + "lane_in", g.lanes(eng(k, "lane_in_sel"), uo), o[e + "lane_in"]),
                (e + "lane_in_h", g.lanes_earlier(eng(k, "lane_in_sel"), uo), o[e + "lane_in_h"]),
                (e + "instr", i[f"g_store_{k}_.u_store.rdata"], o[e + "instr"]),
                (e + "csr_we", wr & mine, o[e + "csr_we"]), (e + "csr_re", rd & mine, o[e + "csr_re"]),
                (e + "csr_addr", a & 31, o[e + "csr_addr"]), (e + "csr_wdata", b.data, o[e + "csr_wdata"]),
                (e + "g_start", g.starts(k), o[e + "g_start"]), (e + "g_stop", (g.g_stop >> at) & 1, o[e + "g_stop"]),
                (e + "rst", g.twin_reset(k), o[e + "rst"]),
                (e + "rx_take", i["u_feed.rx_take"] >> at & 1, o[e + "rx_take"]), (e + "tx_clear", i["u_feed.tx_clear"] >> at & 1, o[e + "tx_clear"]),
                (e + "tx_put", i["u_feed.tx_put"] >> at & 1, o[e + "tx_put"]), (e + "tx_answer", data, o[e + "tx_answer"]),
                (e + "tx_sum", (i["u_crc0.tx_sum"] | i["u_crc1.tx_sum"]) >> at & 1, o[e + "tx_sum"]),
                (e + "rx_sum", (i["u_crc0.rx_sum"] | i["u_crc1.rx_sum"]) >> at & 1, o[e + "rx_sum"]),
                (f"store {k} we", b.writes_program(at), o[f"g_store_{k}_.u_store.we"]),
                (f"store {k} waddr", b.addr & 31, o[f"g_store_{k}_.u_store.waddr"]),
                (f"store {k} wdata", b.data, o[f"g_store_{k}_.u_store.wdata"]),
                (f"store {k} raddr", pick(running, eng(k, "pc_o") & 31, g.store_addr & 31), o[f"g_store_{k}_.u_store.raddr"])]
        for k in range(2):
            c = f"u_crc{k}."
            out_pairs += [(c + "csr_we", wr & is_(a >> 3, (C.CRC0, C.CRC1)[k] >> 3), o[c + "csr_we"]),
                          (c + "csr_addr", a & 7, o[c + "csr_addr"]), (c + "csr_wdata", b.data, o[c + "csr_wdata"])]
            for p, q in (("tx_v", "tx_crc_v"), ("tx_bit", "tx_crc_bit"), ("rx_v", "rx_crc_v"), ("rx_bit", "rx_crc_bit"),
                         ("init_tx", "crc_init_tx"), ("init_rx", "crc_init_rx"),
                         ("tx_sum_v", "tx_sum_v"), ("rx_sum_v", "rx_sum_v")):
                out_pairs.append((c + p, sum(eng(k2, q) << k2 for k2 in range(4)), o[c + p]))
        word = C.choose([i[f"g_store_{k}_.u_store.rdata"] for k in range(4)], g.store_addr >> 5)
        joined = lambda parts: sum(v << sum(w for _, w in parts[:n]) for n, (v, w) in enumerate(parts))
        rest = lambda k: joined([(eng(k, n), w) for n, w in (("pc_o", 6), *((n, 1) for n in (
            "running", "irq", "rx_avail", "tx_space", "tx_crc_v", "rx_crc_v", "crc_init_tx", "crc_init_rx", "tx_sum_v", "rx_sum_v",
            "tx_keep", "rx_keep", "tx_undo", "rx_undo")), ("tx_level", 3), ("rx_level", 3))]
            + [(eng(k, d + "_crc_v") & eng(k, d + "_crc_bit"), 1) for d in ("tx", "rx")] + [(pick(eng(k, "rx_avail"), eng(k, "rx_head"), 0), 9)])
        seen = lambda k: joined([(eng(k, n), w) for n, w in (("lane_out", 4), ("lane_oe", 4), ("lane_in_sel", 20))])
        register = g.read_register(b, Blocks)
        g.watch(uo, [eng(k, "running") for k in range(4)])
        lanes = [pick(eng(k, "lane_stay") == 1, eng(k, "lane_level"), eng(k, "lane_next")) for k in range(4)]
        # `low` says what od, inv and pp are of the lane settings
        outs = [(eng(k, "lane_od") ^ 15) & (lanes[k] ^ eng(k, "lane_inv")) for k in range(4)]
        oes = [eng(k, "lane_od") & (lanes[k] ^ 15) | eng(k, "lane_pp") for k in range(4)]
        out_pairs += [(f"next {n}", v, t) for n, v, t in zip(("uio_out", "uio_oe", "uo_out"), g.next_pins(outs, oes), shown(lambda n: after(r, r.outputs[n])))]
        g.compare(b, [(seen(k), rest(k), eng(k, "csr_rdata"), eng(k, "rx_avail")) for k in range(4)])
        g.clock(i["ui_in"], i["uio_in"], b, register, word, i["u_be.halted"], (Sym(r.state["ui_n"]), Sym(r.state["uio_n"])))
        # value2 is don't-care when the read came from SRAM or nothing was read; the RTL agrees anyway
        out_pairs += [("falling edge, ui", i["ui_in"], r.next["ui_n"]), ("falling edge, uio", i["uio_in"], r.next["uio_n"])]
        out_pairs += [("one writer", 0, stray(r.next))] if ahead else []
        if "be_fast" in r.state:                    # G_CTRL: bit 11 switches fetching ahead on, bit 12 off
            fast, asks = Sym(r.state["be_fast"]), wr & is_(a, 0x80)
            out_pairs += [("fetch ahead", fast, o["u_be.fast"]),
                          ("next fetch ahead", pick(asks & b.data >> 12 & 1, 0, pick(asks & b.data >> 11 & 1, 1, fast)), r.next["be_fast"])]
        return (out_pairs + [(f, getattr(g, f), r.next[v]) for f, v in REGS.items()]
                + [(f"twin_why{p}", g.twin_why[p], r.next[f"tw_why_{p}_"]) for p in range(2)]
                + [(f"guard{k}", g.guard[k], r.next[f"grd_{k}_"]) for k in range(4)] + [(f"guard_lanes{k}", g.guard_lanes[k], r.next[f"grd_l_{k}_"]) for k in range(4)]
                + [(f, sum(v << k for k, v in enumerate(getattr(g, f))), r.next[n]) for f, n in (("guard_on", "grd_on"), ("guard_go", "grd_go"))]
                + [(f"pinsel{p}", g.pinsel[p], r.next[f"pinsel_{p}_"]) for p in range(C.PINS)])
    return check_paths(run, assume)


def reset(src):
    r, g = load(src, BLOCKS + MEMORIES), C.Glue()
    keep = {"ui1", "ui2", "uio1", "uio2", "store_addr", "from_store", "ui_early", "uio_early", "ui_early2", "uio_early2", "twin_read"}
    at = r.next.each(lambda t: r.subst(t, {"rst": 1}))
    valid(z3.And([at[v] == getattr(g, f) for f, v in REGS.items() if f not in keep]
                 + [at[f"pinsel_{p}_"] == 0 for p in range(C.PINS)] + [at[f"tw_why_{p}_"] == 0 for p in range(2)]
                 + [at[f"{n}_{k}_"] == 0 for n in ("grd", "grd_l") for k in range(4)] + [at["grd_on"] == 0] + [at[n] == 0 for n in ("be_fast",) if n in at]
                 + [r.next["rst"] == r.state["rst_a"], r.next["rst_a"] == ~r.inputs["rst_n"]]
                 + [r.subst(r.outputs[f"{b}.rst"], {"rst": 1}) == 1 for b in
                    ["u_be", "u_host", "u_feed", "u_crc0", "u_crc1", "u_h2b", "u_b2h"] + [f"g_eng_{k}_.u_eng" for k in range(4)]]))
    return 0


def low(src):
    """What pins.parts says about the lanes of an engine is so. run_store is running, by a flop of its own that is always
    the opposite of run. And a lane asks its pin to change half a clock late when its own bit says so, or when half-clock
    timing is on and the divider's fraction of a clock is a half or more."""
    r = pins.engine(src, cut=["braavos_fifo"])
    o, opposite = r.outputs, lambda at: at["halt_s"] == ~at["run"]
    valid(opposite(r.next.each(lambda t: r.subst(t, {"rst": 1}))))
    valid(z3.And(opposite(r.next), o["run_store"] == o["running"]), [opposite(r.state)])
    valid(z3.And(pins.parts(o, "")))
    if "lane_late" in o:
        r = pins.engine(src, cut=["braavos_fifo"], half=True)
        later = z3.And(r.state["cfg_half"] == 1, z3.UGE(r.state["frac_acc"], 128))
        valid(z3.And([(z3.Extract(k, k, r.outputs["lane_late"]) == 1) == z3.Or(z3.Extract(k, k, r.state["cfg_late"]) == 1, later) for k in range(4)]))
    return 0


def twins(src):
    """Copies get the same as their originals on every input, so two that agree go on agreeing; whatever then
    leaves one and not the other is noticed; and a pair in reset has let go of its pins a clock later."""
    r = load(src, BLOCKS + MEMORIES)
    for a, b in ((0, 1), (2, 3)):
        on, old, new = (z3.Extract(a // 2, a // 2, r.state[n]) for n in ("tw_on", "tw_bad", "tw_new"))
        e = lambda k: f"g_eng_{k}_.u_eng."
        store = lambda k: f"g_store_{k}_.u_store."
        answers = [n[len(e(a)):] for n in r.inputs if n.startswith(e(a))]
        asked = [n[len(e(a)):] for n in r.outputs if n.startswith(e(a))]
        assert len(answers) > 10 and len(asked) > 8
        same = [r.inputs[e(a) + n] == r.inputs[e(b) + n] for n in answers] + [r.inputs[store(a) + "rdata"] == r.inputs[store(b) + "rdata"]]
        assume = [on == 1, r.state["rst"] == 0] + pins.parts(r.inputs, e(a)) + pins.parts(r.inputs, e(b))
        valid(z3.And([r.outputs[e(a) + n] == r.outputs[e(b) + n] for n in asked]
                     + [r.outputs[store(a) + n] == r.outputs[store(b) + n] for n in ("we", "waddr", "wdata", "raddr")]), assume + same)
        bad = z3.Extract(a // 2, a // 2, r.next["tw_bad"])
        reading = z3.Extract(a // 2, a // 2, r.state["tw_rd_on"])
        valid(bad == 0, assume + same + [old == 0, z3.Or(reading == 0, r.state["rd_q1"] == r.state["tw_rd"])])
        # and that last condition holds again on the next clock
        valid(z3.Or(z3.Extract(a // 2, a // 2, r.next["tw_rd_on"]) == 0, r.next["rd_q1"] == r.next["tw_rd"]), assume + same)
        for n in ("lane_out", "lane_oe", "pc_o", "running", "irq", "rx_avail", "tx_space", "tx_crc_v", "rx_crc_v", "crc_init_tx", "crc_init_rx",
                  "lane_in_sel", "tx_level", "rx_level", "tx_sum_v", "rx_sum_v", "tx_keep", "rx_keep", "tx_undo", "rx_undo"):
            valid(bad == 1, assume + [new == 0, r.inputs[e(a) + n] != r.inputs[e(b) + n]])
        whole = load(src, MEMORIES)
        held = [z3.Extract(a // 2, a // 2, whole.state[n]) == 1 for n in ("tw_bad", "tw_hold")]
        for k in (a, b):
            valid(z3.And(whole.next[e(k) + "cfg_lane"] == 0, whole.next[e(k) + "run"] == 0, whole.next[e(k) + "lane_val"] == 15), held)
    return 0


def halves_shown(src):
    """The whole chip, and what its pins are made to show in this clock: right after the next rising edge, and after the falling
    edge that follows. Both are taken at that one rising edge, so they are terms over the state before it."""
    first, second = load(src, MEMORIES, "first"), load(src, MEMORIES, "second")
    return first, z3.Concat(*shown(first.outputs.get)), after(second, z3.Concat(*shown(second.outputs.get)))


def open_drain(src):
    """Whole chip, any state, any register contents, both halves of the clock: a pin whose lane is open-drain is never driven
    high, a pin that nothing is routed to is never driven, and in reset no pin is driven."""
    r, *both = halves_shown(src)
    for pins_ in both:
        for p in range(8):
            sel = r.state[f"pinsel_{p}_"]
            out, oe = (z3.Extract(p + at, p + at, pins_) == 1 for at in (14, 6))
            for e in range(4):
                for lane in range(4):
                    od = z3.Extract(4 * lane, 4 * lane, r.state[f"g_eng_{e}_.u_eng.cfg_lane"]) == 1
                    valid(z3.Not(z3.And(out, oe)), [z3.Extract(3, 0, sel) == 4 * e + lane, od])
            valid(z3.Not(z3.Or(out, oe)), [z3.Extract(4, 4, sel) == 0])
        valid(r.subst(pins_, {"rst": 1}) == 0)
    valid(z3.And([r.subst(r.next[f"pinsel_{p}_"], {"rst": 1}) == 0 for p in range(14)]))
    return 0


def halves(src, control=None):
    """Whole chip, any state: where no lane is late, both halves of a clock show the same; and where every lane is late, the
    first half shows what the half before it did, unless a register is written. `control` drops one condition: must fail."""
    r, first, second = halves_shown(src)
    s = r.state
    late = lambda v: [s[f"g_eng_{e}_.u_eng.cfg_late"] == v for e in range(4)]
    if control != "write":
        valid(first == second, [] if control == "late" else late(0) + [s[f"g_eng_{e}_.u_eng.cfg_half"] == 0 for e in range(4)])
    if control != "late":
        req = s["u_host.bus_req"] | s["u_be.bus_req"]
        wins = lambda f: z3.If(s["u_host.bus_req"] == 1, s["u_host.bus_" + f], s["u_be.bus_" + f])
        write = z3.And(req == 1, wins("we") == 1, z3.Extract(15, 14, wins("addr")) == 2)
        calm = [s["rst"] == 0, s["tw_new"] == 0, s["tw_bad"] & s["tw_hold"] == 0]
        then = lambda t: z3.substitute(t, *((c, z3.BitVec("then:" + n, c.size())) for n, c in r.inputs.items()),
                                       *((s[n], r.next[n]) for n in s))         # a clock later, with any inputs
        valid(then(first) == second, late(15) + calm + [then(t) for t in calm] + [then(r.next["grd_on"]) == r.next["grd_on"], then(z3.Not(write))]
              + ([] if control else [z3.Not(write)]))
    return 0


def halves_control(src, control):
    try:
        halves(src, control)
    except Counterexample:
        return 0
    raise Undecided(f"still equal without '{control}': the proof is too weak")


def jobs(src):
    return ([(f"top level wiring, registers {lo:#x}-{hi:#x}", glue, (src, lo, hi)) for lo, hi in
             ((0, 0x7F), (0x80, 0x80), (0x81, 0x85), (0x86, 0x8A), (0x8B, 0x8F), (0x90, 0xAF), (0xB0, 0xB3), (0xB4, 0xBF), (0xC0, 0xFF))]
            + [("top level: reset", reset, (src,)), ("an engine's lanes and their parts agree", low, (src,)),
               ("both halves of a clock agree about the pins (whole chip)", halves, (src,)),
               *((f"control: not without '{c}'", halves_control, (src, c)) for c in ("write", "late")),
               ("twins stay equal, and a difference is noticed", twins, (src,)),
               ("open-drain pins are never driven high (whole chip)", open_drain, (src,))])
