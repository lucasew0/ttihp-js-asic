"""Holds the chip to its register table. Drives each register over the host SPI port and asks whether it behaves as docs/registers.md says.

What is checked for certain:
  reset     a register with a reset value, all of whose bits can be read, reads that value after a reset
  rw        a register all of whose fields are rw reads back whatever is written to its bits
  ro ID     the chip's identity is its constant, and a write does not change it
and, one hand-written check for each of the other kinds of access, so that rc, w1c, wo and fifo are not only read from the table:
  rc        the timer counts the clocks
  w1c       the IRQ flag, once a program has set it, is cleared by writing a 1
  wo / rc   GCTRL starts an engine on a write and shows it running, and STOP stops it
  fifo      a word written to a TX queue raises its level and its count

The registers that are not poked this way are listed in SKIP with a reason (they mirror live state, or a write acts on the chip). `left_over` makes sure every register is
either checked or named there, so a new one cannot slip through untested."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

from parse import registers                                    # noqa: E402
from design import CHIP, TOP                                   # noqa: E402
from lib.board import Board                                    # noqa: E402
from braavos import regs as R                                  # noqa: E402
from braavos.bitasm import assemble                            # noqa: E402

# registers whose behaviour is not a plain read/write, each with why it is left to the hand-written checks or to other suites
SKIP = {
    "STATUS": "every bit mirrors the engine's live state; read by the suites that make those states",
    "PC": "the live program counter and X; read by the relations suite",
    "Y": "the live bit count and Y counter",
    "BYTE_STATUS": "the byte-engine's live PC and run bit",
    "MAILBOX_STATUS": "live queue levels; the fifo check drives them",
    "LANES": "the levels the program has set; a reset value only",
    "CFG": "SEARCH_ON reads 0 in the first unit and BUSY is live, so not a plain read/write; its rw bits are exercised by the mend and sum suites",
    "FEED": "a write feeds a byte into the unit (wo); the crc suites do it",
    "RXFIFO": "a read pops a received word; the receive suites do it",
    "MAILBOX": "push to the byte-engine and pop its answers; the mailbox suites do it",
}


def board():
    return Board(CHIP, TOP, ena=1, uio_in=0xF0)


def readable(reg):
    """The bits that can be read back (everything but write-only and fifo)."""
    return sum(f.mask for f in reg.fields if f.access not in ("wo", "fifo"))


def reset_checks():
    """(name, address, read mask, expected) for every register that states a reset and can be read."""
    for r in registers():
        if r.reset is None or any(f.access == "fifo" for f in r.fields) or r.name in ("MAILBOX", "RXFIFO"):
            continue
        m = readable(r)
        if m:
            for a in r.addrs(r.gstride, r.gcount):
                yield r.name, a, m, r.reset & m


def check_reset():
    b = board()
    out = []
    for name, a, m, want in reset_checks():
        got = b.read(a) & m
        out.append((name, hex(a), got == want, hex(got), hex(want)))
    return out


def rw_registers():
    for r in registers():
        if r.name in SKIP:
            continue
        if r.access_of("rw"):
            yield r


def check_rw():
    b = board()
    out = []
    for r in rw_registers():
        m = r.mask
        for a in r.addrs(r.gstride, r.gcount):
            ok = True
            for pat in (0xAAAA & m, 0x5555 & m, 0):
                b.write(a, [pat])
                ok = ok and (b.read(a) & m) == pat
            out.append((r.name, hex(a), ok))
    return out


def check_id():
    b = board()
    a = R.glob(R.G_ID)
    was = b.read(a)
    b.write(a, [0xFFFF])
    return was == R.CHIP_ID and b.read(a) == R.CHIP_ID


def check_timer_counts():
    """rc: the timer counts clocks."""
    b = board()
    t0 = b.read(R.glob(R.TIMER))
    b.clock(80)
    t1 = b.read(R.glob(R.TIMER))
    return (t1 - t0) & 0xFFFF > 0


def check_w1c_irq():
    """w1c: a program raises the IRQ flag, writing a 1 clears it."""
    b = board()
    b.setup_engine(0, assemble("irq\nhalt\n"), div=1)
    b.write(R.glob(R.G_CTRL), [1])
    b.clock(20)
    before = b.read(R.eng(0, R.E_STATUS)) >> 3 & 1
    b.write(R.eng(0, R.E_FLAGS), [1 << 3])
    after = b.read(R.eng(0, R.E_STATUS)) >> 3 & 1
    return before == 1 and after == 0


def check_gctrl_start_stop():
    """GCTRL: write the engine's bit to start it (rc, reads show it running), STOP (wo) stops it."""
    b = board()
    b.setup_engine(0, assemble("a: jmp a\n"), div=1)         # a program that never halts by itself
    b.write(R.glob(R.G_CTRL), [1])
    b.clock(10)
    running = b.read(R.glob(R.G_CTRL)) & 1 and b.read(R.eng(0, R.E_STATUS)) >> 4 & 1
    b.write(R.glob(R.G_CTRL), [1 << 4])                      # STOP engine 0
    b.clock(10)
    stopped = not (b.read(R.glob(R.G_CTRL)) & 1) and not (b.read(R.eng(0, R.E_STATUS)) >> 4 & 1)
    return bool(running) and stopped


def check_fifo_tx():
    """fifo: a word written to a TX queue raises STATUS TX_LEVEL, and reading the queue's address gives its count."""
    b = board()
    empty = (b.read(R.eng(0, R.E_STATUS)) >> 8 & 7) == 0 and b.read(R.eng(0, R.E_TXFIFO)) == 0
    b.write(R.eng(0, R.E_TXFIFO), [0x1234])
    one = (b.read(R.eng(0, R.E_STATUS)) >> 8 & 7) == 1 and b.read(R.eng(0, R.E_TXFIFO)) == 1
    return empty and one


def left_over():
    """Registers that neither a generic nor a hand-written check touches, and that SKIP does not name: should be empty."""
    done = {r.name for r in rw_registers()} | {"ID", "GCTRL", "TIMER", "FLAGS", "TXFIFO"} | set(SKIP)
    done |= {n for n, *_ in reset_checks()}
    return sorted(r.name for r in registers() if r.name not in done)


if __name__ == "__main__":
    print("reset:", sum(ok for _, _, ok, *_ in check_reset()), "of", len(check_reset()))
    print("rw:", sum(ok for *_, ok in check_rw()), "of", len(check_rw()))
    print("id", check_id(), "timer", check_timer_counts(), "w1c", check_w1c_irq(), "gctrl", check_gctrl_start_stop(), "fifo", check_fifo_tx())
    print("left over:", left_over())
