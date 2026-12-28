"""Proofs about the top level: its wiring agrees with model.chip.Glue, and two promises about the pins."""

import os

import z3

from lib import pins
from lib.prove import check_paths, valid
from lib.rtl import Rtl
from lib.sym import Sym, pick
from model import chip as C
from model.engine import bit

FILES = ["project.v", "braavos_bit_engine.v", "braavos_fifo.v", "braavos_byte_engine.v", "braavos_crc.v",
         "braavos_host_spi.v", "braavos_store.v", "sram_bb.v"]
MEMORIES = ["braavos_store", "RM_IHPSG13_1P_512x16_c2_bm_bist"]
BLOCKS = ["braavos_bit_engine", "braavos_fifo", "braavos_byte_engine", "braavos_crc", "braavos_host_spi"]
TOP = "tt_um_lucasew0_braavos"

REGS = dict(ui1="ui_s1", ui2="ui_s2", uio1="uio_s1", uio2="uio_s2", byte_run="be_run", byte_reset="be_rst_req",
            g_start="g_start", g_stop="g_stop", host_irq="host_irq", timer="timer", ram_on="sram_men",
            ram_write="sram_wen", ram_addr="sram_addr", ram_data="sram_din", store_addr="bank_raddr",
            from_store="rd_bank1", read1="rd1", read2="rd2", from_ram1="rd_sram1", from_ram2="rd_sram2",
            by_byte1="rd_by_be1", by_byte2="rd_by_be2", value1="rd_q1", value2="rd_q2")

EARLY = dict(ui_early="ui_h1", uio_early="uio_h1", ui_early2="ui_h2", uio_early2="uio_h2")       # chips with half-clock pins only


def registers(r):
    return {**REGS, **EARLY} if "ui_h1" in r.state else REGS


_cache = {}


def load(src, cut):
    if (src, len(cut)) not in _cache:
        if "braavos_bit_engine" in cut:
            _cache[src, len(cut)] = pins.chip(src, FILES, TOP, cut)
        else:                                                   # whole chip: half-clock pins in any setting
            files = [os.path.join(src, f) for f in FILES + [pins.PIN]]
            _cache[src, len(cut)] = Rtl([f for f in files if os.path.exists(f)], TOP, cut=cut)
    return _cache[src, len(cut)]


class Port:
    pass


def glue(src, lo, hi):
    """Every pin of every block, every register of the top level; blocks answer with anything at all.
    Register addresses lo..hi, to split the work."""
    r = load(src, BLOCKS + MEMORIES)
    i, o = {n: Sym(v) for n, v in r.inputs.items()}, r.outputs
    eng = lambda k, p: i[f"g_eng_{k}_.u_eng.{p}"]
    ca = lambda n: z3.Extract(7, 0, r.inputs[n])
    addr = z3.If(r.inputs["u_host.bus_req"] == 1, ca("u_host.bus_addr"), ca("u_be.bus_addr"))
    assume = [r.state["rst"] == 0, z3.UGE(addr, lo), z3.ULE(addr, hi)]

    class Blocks:
        engine_read = staticmethod(lambda k, a: C.choose([eng(x, "csr_rdata") for x in range(4)], k))
        running = staticmethod(lambda: sum(eng(k, "running") << k for k in range(4)))
        crc_read = staticmethod(lambda k, a: i[f"u_crc{k}.csr_rdata"])
        mailbox_head = staticmethod(lambda by_host: pick(by_host, i["u_b2h.rdata"], i["u_h2b.rdata"]))
        mailbox_levels = staticmethod(lambda: (i["u_h2b.level"], i["u_b2h.level"]))
        byte_pc = staticmethod(lambda: i["u_be.pc_o"])
    for f in ("u_h2b", "u_b2h"):
        assume.append((r.inputs[f + ".empty"] == 1) == (r.inputs[f + ".level"] == 0))

    def run():
        g = C.Glue(**{f: Sym(r.state[v]) for f, v in registers(r).items()},
                   pinsel=[Sym(r.state[f"pinsel_{p}_"]) for p in range(C.PINS)])
        host, byte = Port(), Port()
        for f, v in (("req", "bus_req"), ("we", "bus_we"), ("addr", "bus_addr"), ("data", "bus_wdata")):
            setattr(host, f, i["u_host." + v])
            setattr(byte, f, i["u_be." + v])
        host.spec = i["u_host.bus_spec"]
        out, oe, uo = g.drive([eng(k, "lane_out") for k in range(4)], [eng(k, "lane_oe") for k in range(4)])
        b = g.bus(host, byte)
        a, wr, rd = b.addr & 255, b.writes_register(), b.reads_register()
        is_ = lambda x, y: pick(x == y, 1, 0)
        data = g.read_data(i["sram.A_DOUT"])
        any_ = lambda name: pick(sum(eng(k, name) << k for k in range(4)) != 0, 1, 0)
        events = (sum(eng(k, "rx_avail") << k for k in range(4)) | (any_("tx_space") << 4)
                  | ((i["u_h2b.empty"] ^ 1) << 5) | (any_("irq") << 6) | (is_(g.timer, 0xFFFF) << 7))
        box = is_(a, C.MAILBOX)
        out_pairs = [
            ("uo_out", uo | (g.host_irq << 6) | (i["u_host.miso"] << 7), o["uo_out"]),
            ("uio_out", out, o["uio_out"]), ("uio_oe", oe, o["uio_oe"]),
            ("host sck", bit(g.ui2, 7), o["u_host.sck"]), ("host csn", bit(g.ui2, 6), o["u_host.csn"]),
            ("host mosi", bit(g.ui2, 5), o["u_host.mosi"]),
            ("host valid", g.read2 & (g.by_byte2 ^ 1), o["u_host.bus_rvalid"]), ("host data", data, o["u_host.bus_rdata"]),
            ("byte valid", g.read2 & g.by_byte2, o["u_be.bus_rvalid"]), ("byte data", data, o["u_be.bus_rdata"]),
            ("byte grant", byte.req & (host.req ^ 1), o["u_be.bus_gnt"]), ("byte run", g.byte_run, o["u_be.run"]),
            ("byte reset", g.byte_reset, o["u_be.rst"]), ("events", events, o["u_be.events"]),
            ("to_byte push", wr & box & b.by_host, o["u_h2b.push"]), ("to_byte pop", rd & box & (b.by_host ^ 1), o["u_h2b.pop"]),
            ("to_host push", wr & box & (b.by_host ^ 1), o["u_b2h.push"]), ("to_host pop", rd & box & b.by_host, o["u_b2h.pop"]),
            ("to_byte data", b.data, o["u_h2b.wdata"]), ("to_host data", b.data, o["u_b2h.wdata"]),
            ("ram on", g.ram_on, o["sram.A_MEN"]), ("ram write", g.ram_write, o["sram.A_WEN"]),
            ("ram read", g.ram_write ^ 1, o["sram.A_REN"]), ("ram addr", g.ram_addr, o["sram.A_ADDR"]),
            ("ram data", g.ram_data, o["sram.A_DIN"]), ("ram mask", 0xFFFF, o["sram.A_BM"]), ("ram bist", 0, o["sram.A_BIST_EN"])]
        for k in range(4):
            e, mine = f"g_eng_{k}_.u_eng.", is_(a >> 5, k)
            running = eng(k, "running")
            out_pairs += [
                (e + "lane_in", g.lanes(eng(k, "lane_in_sel"), uo), o[e + "lane_in"]),
                (e + "instr", i[f"g_store_{k}_.u_store.rdata"], o[e + "instr"]),
                (e + "csr_we", wr & mine, o[e + "csr_we"]), (e + "csr_re", rd & mine, o[e + "csr_re"]),
                (e + "csr_addr", a & 31, o[e + "csr_addr"]), (e + "csr_wdata", b.data, o[e + "csr_wdata"]),
                (e + "g_start", (g.g_start >> k) & 1, o[e + "g_start"]), (e + "g_stop", (g.g_stop >> k) & 1, o[e + "g_stop"]),
                (f"store {k} we", b.writes_program(k), o[f"g_store_{k}_.u_store.we"]),
                (f"store {k} waddr", b.addr & 31, o[f"g_store_{k}_.u_store.waddr"]),
                (f"store {k} wdata", b.data, o[f"g_store_{k}_.u_store.wdata"]),
                (f"store {k} raddr", pick(running, eng(k, "pc_o") & 31, g.store_addr & 31), o[f"g_store_{k}_.u_store.raddr"])]
        for k in range(2):
            c = f"u_crc{k}."
            out_pairs += [(c + "csr_we", wr & is_(a >> 3, (C.CRC0, C.CRC1)[k] >> 3), o[c + "csr_we"]),
                          (c + "csr_addr", a & 7, o[c + "csr_addr"]), (c + "csr_wdata", b.data, o[c + "csr_wdata"])]
            for p, q in (("tx_v", "tx_crc_v"), ("tx_bit", "tx_crc_bit"), ("rx_v", "rx_crc_v"), ("rx_bit", "rx_crc_bit"),
                         ("init_tx", "crc_init_tx"), ("init_rx", "crc_init_rx")):
                out_pairs.append((c + p, sum(eng(k2, q) << k2 for k2 in range(4)), o[c + p]))
        word = C.choose([i[f"g_store_{k}_.u_store.rdata"] for k in range(4)], g.store_addr >> 5)
        half = "ui_h1" in r.state
        if half:
            out_pairs += [(f"g_eng_{k}_.u_eng.lane_in_h", g.lanes_earlier(eng(k, "lane_in_sel"), uo), o[f"g_eng_{k}_.u_eng.lane_in_h"]) for k in range(4)]
            out_pairs += [("falling edge, ui", i["ui_in"], r.next["ui_n"]), ("falling edge, uio", i["uio_in"], r.next["uio_n"])]
        falling = (Sym(r.state["ui_n"]), Sym(r.state["uio_n"])) if half else None
        g.clock(i["ui_in"], i["uio_in"], b, g.read_register(b, Blocks), word, i["u_be.halted"], falling)
        # value2 is don't-care when the read came from SRAM or nothing was read; the RTL agrees anyway
        return (out_pairs + [(f, getattr(g, f), r.next[v]) for f, v in registers(r).items()]
                + [(f"pinsel{p}", g.pinsel[p], r.next[f"pinsel_{p}_"]) for p in range(C.PINS)])
    return check_paths(run, assume)


def reset(src):
    r, g = load(src, BLOCKS + MEMORIES), C.Glue()
    keep = {"ui1", "ui2", "uio1", "uio2", *EARLY, "store_addr", "from_store"}
    at = {n: r.subst(t, {"rst": 1}) for n, t in r.next.items()}
    valid(z3.And([at[v] == getattr(g, f) for f, v in registers(r).items() if f not in keep]
                 + [at[f"pinsel_{p}_"] == 0 for p in range(C.PINS)]
                 + [r.next["rst"] == r.state["rst_a"], r.next["rst_a"] == ~r.inputs["rst_n"]]
                 + [r.subst(r.outputs[f"{b}.rst"], {"rst": 1}) == 1 for b in
                    ["u_be", "u_host", "u_crc0", "u_crc1", "u_h2b", "u_b2h"] + [f"g_eng_{k}_.u_eng" for k in range(4)]]))
    return 0


def open_drain(src):
    """Whole chip, any state, any register contents: a pin whose lane is open-drain is never driven high,
    a pin that nothing is routed to is never driven, and right after reset no pin is driven."""
    r = load(src, MEMORIES)
    for p in range(8):
        sel = r.state[f"pinsel_{p}_"]
        out, oe = (z3.Extract(p, p, r.outputs[n]) == 1 for n in ("uio_out", "uio_oe"))
        for e in range(4):
            for lane in range(4):
                od = z3.Extract(4 * lane, 4 * lane, r.state[f"g_eng_{e}_.u_eng.cfg_lane"]) == 1
                valid(z3.Not(z3.And(out, oe)), [z3.Extract(3, 0, sel) == 4 * e + lane, od])
        valid(z3.Not(z3.Or(out, oe)), [z3.Extract(4, 4, sel) == 0])
    valid(z3.And([r.subst(r.next[f"pinsel_{p}_"], {"rst": 1}) == 0 for p in range(14)]))
    return 0


def jobs(src):
    return ([(f"top level wiring, registers {lo:#x}-{hi:#x}", glue, (src, lo, hi)) for lo, hi in
             ((0, 0x7F), (0x80, 0x8F), (0x90, 0xAF), (0xB0, 0xFF))]
            + [("top level: reset", reset, (src,)), ("open-drain pins are never driven high (whole chip)", open_drain, (src,))])
