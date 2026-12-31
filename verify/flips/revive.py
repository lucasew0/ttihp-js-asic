"""Bring the chip back to work over the host's SPI port alone, whatever its registers hold.

`scramble(dut, rng)` gives every register, program word and memory word of the running chip a random value.
`revive(h)` is the host's way back: only SPI writes and reads, no reset pin. Afterwards the chip has to behave
as it does after a reset, so the project's ordinary tests can judge it (`no_reset.py`)."""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../../sw"), os.path.join(HERE, "../../test")]

from braavos import byteasm, regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

SRC = os.environ.get("CHIP_SRC", os.path.join(HERE, "../../src"))

# Leaves one engine as after a reset: queue to the pins empty, nothing left in the shift registers, counters or flags.
EMPTY = assemble("""
        pull
        pull
        pull
        pull
        pull
        pull
        pull                    ; a queue whose count was hit can claim to hold seven words
        ld x 15
zeros:  out l0 tsr              ; zeros move in, and the last bit sent is a 0
        jmp x-- zeros
        wait high l0            ; lane 0 reads a constant 1: the last level seen is a 1
        ld x 0
        ld y 0
        clr reflex coll err rx
        crcinit rx              ; the only thing that takes away "a checksum bit was wrong"
        halt
""")
MAILBOX = byteasm.assemble("\n".join(["in r1, 0xB0"] * 7 + ["halt"]))[0]


async def empty(h, engines):
    """Engines back to what a reset leaves, the others untouched."""
    from cocotb.triggers import ClockCycles
    bits = sum(1 << e for e in engines)
    await h.write(R.glob(R.G_CTRL), bits << 4)
    for e in engines:
        await h.write(R.eng(e, R.E_REFLEX), [0] * 8)
        await h.load_bits(e, EMPTY)
        # no line code, no queue used by OUT or IN; lane 0 reads source 14, a constant 0, turned round
        await h.write(R.eng(e, R.E_START), [0, 63, 1, 0, 0, 0, 0x4, 14, 0, 0])
    await h.write(R.glob(R.G_CTRL), bits)
    await ClockCycles(h.dut.clk, 100)
    for e in engines:
        for _ in range(7):
            await h.read(R.eng(e, R.E_RXFIFO))
        await h.write(R.eng(e, R.E_START), [0, 63, 1, 0, 0, 0, 0, 0, 0, 0])
        await h.write(R.eng(e, R.E_FLAGS), 0x020F)
        await h.write(R.eng(e, R.E_PC), 0xF)                          # lanes released


async def revive(h):
    from cocotb.triggers import ClockCycles
    h._set(6, 1)                                                    # chip select high ends any transfer
    await ClockCycles(h.dut.clk, 12)
    await h.write(R.glob(R.G_CTRL), 0x06F0)                          # stop the engines, stop and reset the byte-engine
    await h.write(R.glob(R.G_PINSEL), [0] * 14)
    await empty(h, range(4))
    await h.write(0, MAILBOX)
    await h.write(R.glob(R.G_CTRL), 0x0100)
    await ClockCycles(h.dut.clk, 400)
    await h.write(R.glob(R.G_CTRL), 0x0600)
    for _ in range(7):
        await h.read(R.glob(R.MBOX))
    for c in (R.CRC0, R.CRC1):
        await h.write(R.glob(c), [0] * 7)
    await h.write(R.glob(R.HOST_IRQ), 0)
    await h.write(R.glob(R.TIMER), 0)


def clocked(file):
    """Names a Verilog file assigns with <=: its registers."""
    text = re.sub(r"//.*", "", open(file).read())
    return set(re.findall(r"(?:^|[;:)]|\bbegin\b|\belse\b)\s*(\w+)\s*(?:\[[^=;]*?\])?\s*<=", text, flags=re.M))


FILES = {"": "project.v", "u_host": "braavos_host_spi.v", "u_be": "braavos_byte_engine.v", "u_eng": "braavos_bit_engine.v",
         "fifo": "braavos_fifo.v", "u_crc": "braavos_crc.v", "u_store": "braavos_store.v"}


def registers(dut):
    """[(name, handle, bits)] of everything that stores a value, program words included, the memory not."""
    top = dut.user_project
    names = {k: clocked(os.path.join(SRC, v)) for k, v in FILES.items()}
    out = []

    def add(block, kind, where):
        for n in sorted(names[kind]):
            try:
                x = getattr(block, n)
            except AttributeError:
                continue
            if type(x).__name__ == "ArrayObject":
                out.extend((f"{where}{n}[{i}]", x[i], len(x[i])) for i in x.range)
            else:
                out.append((where + n, x, len(x)))
    add(top, "", "")
    add(top.u_host, "u_host", "host.")
    add(top.u_be, "u_be", "byte.")
    for b in ("u_h2b", "u_b2h"):
        add(getattr(top, b), "fifo", b + ".")
    for b in ("u_crc0", "u_crc1"):
        add(getattr(top, b), "u_crc", b + ".")
    for e in range(4):
        g = top.g_eng[e].u_eng
        add(g, "u_eng", f"eng{e}.")
        add(g.u_txf, "fifo", f"eng{e}.txf.")
        add(g.u_rxf, "fifo", f"eng{e}.rxf.")
        s = top.g_store[e].u_store
        add(s, "u_store", f"store{e}.")
        out.extend((f"store{e}[{w}]", s.g_word[w].word, 16) for w in range(32))
    return [(n, x, b) for n, x, b in out if n not in ("rst", "rst_a")]     # those two are the reset itself


def memory(dut):
    return dut.user_project.sram.i_SRAM_1P_behavioral_bm_bist.memory


def known(dut):
    """The words of the queues are unknown after a reset; the host may read them here."""
    for n, x, _ in registers(dut):
        if re.search(r"mem\d$", n):
            x.value = 0
    return 0


def scramble(dut, rng, in_step=False, only=''):
    regs = [x for x in registers(dut) if x[0].startswith(only)]
    new = {n: rng.getrandbits(b) for n, _, b in regs}
    if in_step:
        for n in new:
            if n.endswith(".wp"):
                new[n] = (new[n[:-2] + "rp"] + new[n[:-2] + "cnt"]) % 4
    for n, x, _ in regs:
        x.value = new[n]
    m = memory(dut)
    for i in range(0 if only else 512):
        m[i].value = rng.getrandbits(16)
    return sum(b for _, _, b in regs)
