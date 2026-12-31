"""One bit-engine as good as new, over the host's SPI port, while the rest of the chip goes on.

The reset pin would stop everything. Stopping an engine and loading the next program leaves behind what the old one did: words in both queues, the levels of the lanes, X, Y, the shift
registers, the last bit seen, flags, the reflex table. Some of that the host can't reach at all, so a small program in the engine itself takes it away (EMPTY, from idea 21, which used it for
the whole chip). proofs.py: from every state, and no step can be left out."""

import lib.board  # noqa: F401  (puts sw/ on the path)
from braavos import regs as R
from flips.revive import EMPTY, MAILBOX

CLOCKS = 48                                     # that the program needs at most; a write over SPI takes longer
# What EMPTY does goes on lanes that nobody drives from the first write on. Lane 0 reads source 14, a constant 0, upside down
BEFORE = [(R.E_LANECFG, [0x0004, 14]), (R.E_START, [0, 63, 1, 0, 0, 0])]
AFTER = [(R.E_REFLEX, [0] * 8), (R.E_LANECFG, [0] * 4), (R.E_PC, [15]), (R.E_FLAGS, [0x20F])]           # E_PC: a write there sets the lanes


def transfers(e):
    """[(address, words)]: write these one after the other, then read R.E_RXFIFO seven times (four are enough if no bit has turned over)"""
    out = [(R.glob(R.G_CTRL), [0x10 << e])]
    out += [(R.eng(e, a), w) for a, w in BEFORE]
    out += [(R.BANK_BASE + R.STORE_WORDS * e, EMPTY.words), (R.glob(R.G_CTRL), [1 << e])]
    return out + [(R.eng(e, a), w) for a, w in AFTER]


async def wash(host, e):
    """`host`: what test/braavos_host.py calls Host"""
    for a, w in transfers(e):
        await host.write(a, w)
    for _ in range(7):
        await host.read(R.eng(e, R.E_RXFIFO))


async def wash_all(host):
    """The whole chip without its reset pin. Only the program stores and the memory keep what they had, and no program may rest on that (idea 102)"""
    await host.write(R.glob(R.G_CTRL), [0x6F0])                         # stop the engines, stop and reset the byte-engine
    await host.write(R.glob(R.G_PINSEL), [0] * 14)
    for e in range(4):
        await wash(host, e)
    await host.write(R.SRAM_BASE, MAILBOX)                              # only the byte-engine can take the host's words out of the mailbox
    await host.write(R.glob(R.G_CTRL), [0x500])
    for _ in range(4):
        await host.read(R.glob(R.G_ID))                                 # time for it
    await host.write(R.glob(R.G_CTRL), [0x600])
    for _ in range(7):
        await host.read(R.glob(R.MBOX))
    for c in (R.CRC0, R.CRC1):
        await host.write(R.glob(c), [0] * 7)
    await host.write(R.glob(R.HOST_IRQ), [0])
    await host.write(R.glob(R.TIMER), [0])
