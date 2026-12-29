"""python verify/heldout/listen.py [name ...]: the other direction. The chip hears what run.py lets it send.

In run.py 29 of the 45 protocols are only sent. Here a second chip listens to 17 of them. Its wires carry the recording that sigrok has read,
played back slower and faster than it was made and with a random start, because no real sender has our clock. What the listener's program
puts into the chip's memory is written out in sigrok's words and must be, line for line, what sigrok said about the same recording."""

import argparse
import multiprocessing
import re
import time
import traceback
import zlib

import run
from bench import Bench, basm, R
from round1 import parity, word

BUF = 24
KEEP = """
      li r1, BUF
      li r2, 23
loop: waitev 1                  ; engine 0 has a word: into memory with it
      in r3, 13
      st r3, [r1+0]
      addi r1, r1, 1
      st r1, [r2+0]             ; how far we are, for the host
      b loop
"""


class Ear(Bench):
    """A chip that listens on ui[0..4] to wires that somebody recorded"""

    def __init__(self, seed):
        self.moves = []
        super().__init__(seed)
        code, _ = basm(KEEP, consts={"BUF": BUF})
        assert len(code) <= 23
        self.write(R.SRAM_BASE, code + [0] * (23 - len(code)) + [BUF])

    def play(self, pins, wires, speed, times=1):
        """`pins` as Bench.record() makes them, `wires`: pins there that go to ui[0], ui[1], ..."""
        t0, end = pins[0][0], pins[-1][0]
        self.moves, t, was = [], self.n + self.rng.uniform(5000, 9000), None
        for _ in range(times):
            for n, v in pins:
                level = sum((v >> p & 1) << i for i, p in enumerate(wires))
                if level != was:
                    self.moves.append((round(t + (n - t0) / speed), level))
                    was = level
            t += (end - t0) / speed + 60 * 500
        self.moves.reverse()
        self.ui = self.moves[-1][1]                                     # the wires rest before the listener starts
        self.write(R.glob(R.G_CTRL), 0x101)
        while self.moves:
            self.clock(max(1, self.moves[-1][0] - self.n))
        self.wait(self.rest)

    def clock(self, n=1):
        while n > 0:
            while self.moves and self.moves[-1][0] <= self.n:
                self.ui = self.moves.pop()[1]
            k = min(n, self.moves[-1][0] - self.n) if self.moves else n
            super().clock(k)
            n -= k

    def ear(self, text, tick, **k):
        lanes = k.pop("lanes", (0,))
        read = {i: R.ui(w) for i, w in enumerate(lanes)}
        self.engine(0, text, tick, read=read, autopush=True, **k)
        if lanes == (0, 0):                                             # lane 1 is the same wire upside down
            self.write(R.eng(0, R.E_LANECFG), R.lane_cfg({1: {"inv_in"}}))
        self.rest = 500 + tick / 25                                     # us in which the last bit is surely over

    def words(self):
        n = self.read(R.SRAM_BASE + 23) - BUF
        return [self.read(R.SRAM_BASE + BUF + i) for i in range(n)]


def stream(words, n=16):
    return [w >> i & 1 for w in words for i in reversed(range(n))]


def number(bs, lsb=False):
    return word(bs[::-1] if lsb else bs)


# Manchester, any kind: there is always an edge in the middle of a bit. Three quarters of a bit later the line shows the first half of the
# next one, and that also says which way the next edge goes. 16 ticks to a bit.
MIDDLES = """
        s:  nop [7]
            nop [1]
            in l{0}
            jmp pin l0 h
            wait rise l0 resync
            jmp s
        h:  wait fall l0 resync
            jmp s
"""
# Biphase mark: an edge starts every bit, and a 1 has one more in its middle. Seen from three quarters of the bit the line is
# where the first edge brought it (0) or back again (1). Lane 1 is the same wire upside down. 16 ticks to a bit
BIPHASE = """
        .wrap_target
            wait rise l0 resync
            nop [7]
            nop [2]
            in l1
            jmp !pin l0 .wrap_target_
        hi: wait fall l0 resync
            nop [7]
            nop [2]
            in l0
            jmp pin l0 hi
        .wrap"""
BIPHASE = BIPHASE.replace(".wrap_target\n", ".wrap_target\n        lo:\n").replace(".wrap_target_", "lo")


# Every function: the wires, the speeds, how the listener is loaded, and how its words read in sigrok's language
def tlc5620(e, play, says):
    """The converter reads at the fall of the clock"""
    e.ear(".wrap_target\nwait fall l0\nin l1\n.wrap", 16.7, lanes=(0, 1), rx_bits=11)
    play([8, 9])
    return [x for w in e.words() for x in (f"DAC select: DAC{'ABCD'[w >> 9]}", f"Gain: x{(w >> 8 & 1) + 1}", f"DAC value: {w & 255}")], \
        [x for x in says if re.match("DAC sel|Gain|DAC val", x)]


def tdm_audio(e, play, says):
    e.ear("wait rise l2\nwait rise l0\n.wrap_target\nwait rise l0\nin l1\n.wrap", 16.7, lanes=(0, 1, 2))
    play([8, 9, 10])
    return [f"Channel {i % 8 + 1}: {v:04x}" for i, v in enumerate(e.words())], says


def i2s(e, play, says):
    """It starts at the first right channel, when the word select has moved for the first time"""
    e.ear("wait rise l2\nwait rise l0\n.wrap_target\nwait rise l0\nin l1\n.wrap", 16.7, lanes=(0, 1, 2))
    play([8, 9, 10])
    got = [f"{('Right', 'Left')[i & 1]} channel: {v:08x}" for i, v in enumerate(e.words())]
    return got, says[1:]


def wiegand(e, play, says):
    """A pulse on either wire is a bit, and D0 already says which"""
    e.ear("""
        .wrap_target
        a:  jmp !pin l0 bit
            jmp pin l1 a
        bit: in l0
        r:  jmp !pin l0 r
        s:  jmp !pin l1 s
        .wrap""", 1000, lanes=(0, 1), rx_bits=13)
    play([8, 9])
    w = e.words()
    return [f"26 bits {x << 13 | y:026b}" for x, y in zip(w[::2], w[1::2])], says


def ook(e, play, says):
    """The listener finds the phase at the first bit that differs from the one before. The preamble is only ones, so the message
    starts at the first 0, and what comes before it does not count"""
    e.ear("wait rise l0\nwait fall l0 resync\n.wrap_target" + MIDDLES.format(0) + ".wrap", 1e9 / 1024 / 16)
    play([8], times=2)
    bs, got, at = "".join(map(str, stream(e.words()))), [], 0
    while len(got) < 2 and (m := re.compile("1{15,}|0{15,}").search(bs, at)):
        start = m.end() - (m[0][0] == "0")
        got.append(bs[start:start + 72])
        at = start + 72
    return list("".join(got)), says[24:96] + says[96 + 24:]


def em4100(e, play, says):
    """An RFID reader: nine ones, ten digits with a parity bit each, a row of parity bits, a 0"""
    e.ear("wait fall l0 resync\n.wrap_target" + MIDDLES.format(0) + ".wrap", 512000 / 16)
    play([8])
    bs, got = stream(e.words()), []
    i = 0
    while i + 64 <= len(bs):
        t = bs[i:i + 64]
        rows = [t[9 + 5 * k:14 + 5 * k] for k in range(10)]
        if t[:9] == [1] * 9 and not t[63] and not any(sum(r) & 1 for r in rows) and not any(sum(c) & 1 for c in zip(*[r[:4] for r in rows], t[59:63])):
            got.append("Tag: " + "".join(f"{number(r[:4]):X}" for r in rows))
            i += 64
        else:
            i += 1
    return got[:len(says)], says


def ir_rc5(e, play, says):
    """The first edge is the middle of the first bit, which is always 1. 13 more follow, then the line rests and reads as a 0"""
    e.ear("wait rise l0 resync\n.wrap_target" + MIDDLES.format(1) + ".wrap", 1778000 / 16, lanes=(0, 0), rx_bits=14)
    play([8])
    names, got = run.round4.runpy.run_path(run.round4.LISTS), []
    for w in e.words():
        w >>= 1
        addr, cmd = w >> 6 & 31, w & 63
        keys = names["command"]["VCR" if addr in (5, 6) else "TV"]
        got += ["Startbit1: 1", f"Startbit2: {w >> 12}", f"Togglebit: {w >> 11 & 1}", f"Address: {addr} ({names['system'].get(addr, ['Unknown'])[0]})",
                f"Command: {cmd} ({keys.get(cmd, ['Unknown'])[0]})"]
    return got, says


def ir_rc6(e, play, says):
    """A long leader, a start bit, three bits of mode, a toggle bit of double length, 16 bits"""
    e.ear("""
        .wrap_target
            wait rise l0            ; the leader
            wait fall l0
            wait rise l0
            wait fall l0 resync     ; the middle of the start bit
            ld y 1
            ld x 3
        s:  nop [7]
            in l0
            jmp pin l0 h
            wait rise l0 resync
            jmp n
        h:  wait fall l0 resync
        n:  jmp x-- s
            ld x 15
            nop [6]                 ; the second half of the toggle bit is one half longer
            jmp y-- s
        .wrap""", 889000 / 16, rx_bits=10)
    play([8])
    w, got = e.words(), []
    for x, y in zip(w[::2], w[1::2]):
        v = x << 10 | y
        got += ["Synchronisation", "Startbit", f"Field: {v >> 17}", f"Toggle: {v >> 16 & 1}", f"Address: {v >> 8 & 255:02X}", f"Data: {v & 255:02X}"]
    once = [x for i, x in enumerate(says) if not (says[i:i + 4] == says[i + 4:i + 8] and x == "Synchronisation" or
                                                  any(says[j] == "Synchronisation" and says[j:j + 4] == says[j + 4:j + 8] for j in range(max(0, i - 3), i)))]
    return got, once            # sigrok says the header twice when the address starts with the toggle bit's level


def ir_nec(e, play, says):
    """The time from one pulse to the next is the bit: 2 units or 4"""
    e.ear("""
        .wrap_target
            wait rise l0            ; the leader
            wait fall l0
            ld y 31
            wait rise l0 resync     ; 16 ticks to a unit
        b:  nop [7]
            nop [7]
            nop [6]
            ld x 11
        c:  jmp pin l0 zero         ; the next pulse is there after 2 units
            jmp x-- c
            in l1
            wait rise l0 resync
            jmp n
        zero: in l1
        n:  jmp y-- b
        .wrap""", 562500 / 16, lanes=(0, 0), lsb=True)
    play([8])
    w, got = e.words(), []
    for x, y in zip(w[::2], w[1::2]):
        got += ["Leader code", f"Address: 0x{x & 255:02X}", f"Address#: 0x{x >> 8:02X}", f"Command: 0x{y & 255:02X}", f"Command#: 0x{y >> 8:02X}"]
    return got, says


def rc_encode(e, play, says):
    """Every bit starts with a rise. In its middle a long pulse is still high. The sync looks like a 0 and a long rest"""
    e.ear(".wrap_target\nwait rise l0 resync\nnop [6]\nin l0\n.wrap", 1400000 / 16, rx_bits=5)
    play([8])
    bs, got = stream(e.words(), 5), []
    for i in range(0, len(bs) - 24, 25):
        got += [{(0, 0): "0", (1, 1): "1", (0, 1): "f"}.get(tuple(bs[i + k:i + k + 2]), "U") for k in range(0, 24, 2)] + ["Sync"]
    return got, says


def qi(e, play, says):
    """The charger's side: frames of 11 bits after a preamble of ones"""
    e.ear(BIPHASE, 500000 / 16, lanes=(0, 0))
    play([8], times=2)
    bs, got, i, packet = stream(e.words()), [], 0, []
    while i + 11 <= len(bs):
        f = bs[i:i + 11]
        if f[0] == 0 and f[10] == 1 and (packet or bs[max(0, i - 8):i] == [1] * 8):
            v = number(f[1:9], True)
            assert parity(v) ^ f[9], "parity"
            packet.append(v)
            i += 11
            size = {0x01: 1, 0x71: 7, 0x03: 1, 0x04: 1}[packet[0]]
            if len(packet) == size + 2:
                x = 0
                for v in packet:
                    x ^= v
                k, d = packet[0], packet[1:-1]
                got += [f"{v:02x}" for v in packet]
                got += [f"Signal Strength: {d[0]}" if k == 1 else f"Control Error: {d[0] - 256 * (d[0] > 127)}" if k == 3 else f"Received Power: {d[0]}" if k == 4 else
                        "Identification: Version = {}.{}, Manufacturer = {:02x}{:02x}, Device = {:02x}{:02x}{:02x}{:02x}".format(
                            d[0] >> 4, d[0] & 15, d[1], d[2], d[3] & 0x7F, *d[4:]), "Checksum OK" if x == 0 else "Checksum error"]
                packet = []
        else:
            i += 1
    return got[:len(says)], says


def usb_power_delivery(e, play, says):
    """The phone's side: 64 bits of preamble, then five bits for four"""
    e.ear(BIPHASE, 1e9 / 300000 / 16, lanes=(0, 0))
    play([8], times=2)
    from round3 import CODE_4B5B, EOP, SYNC1, SYNC2
    bs, got, i = stream(e.words()), [], 0
    sop = [x >> k & 1 for x in (SYNC1, SYNC1, SYNC1, SYNC2) for k in range(5)]
    names = {(1, 1): "SOURCE CAP", (1, 0): "GOOD CRC", (2, 1): "REQUEST", (3, 0): "ACCEPT", (6, 0): "PS RDY", (15, 1): "VDM"}
    while i + 20 <= len(bs):
        if bs[i:i + 20] != sop:
            i += 1
            continue
        i, half = i + 20, []
        while i + 5 <= len(bs) and (s := number(bs[i:i + 5], True)) != EOP:
            half.append(CODE_4B5B.index(s))
            i += 5
        if i + 5 > len(bs):
            break                                   # the end of the second round is not a full word yet
        data = bytes(x | y << 4 for x, y in zip(half[::2], half[1::2]))
        body, crc = data[:-4], int.from_bytes(data[-4:], "little")
        assert zlib.crc32(body) == crc, "CRC"
        h = int.from_bytes(body[:2], "little")
        got += ["SOP", f"H:{h:04x}", f"(r{(h >> 6 & 3) + 1}) {('SNK', 'SRC')[h >> 8 & 1]}[{h >> 9 & 7}]: {names[h & 15, int(h >> 12 & 7 > 0)]}"]
        got += [f"[{k}]{int.from_bytes(body[2 + 4 * k:6 + 4 * k], 'little'):08x}" for k in range(h >> 12 & 7)] + [f"CRC:{crc:08x}", "EOP"]
    return got[:len(says)], says


def graycode(e, play, says):
    """Four tracks, looked at every 32 us. Only one of them changes at a time, so no look can catch a wrong place"""
    e.ear(".wrap_target\nin l0\nin l1\nin l2\nin l3 [4]\n.wrap", 4000, lanes=(0, 1, 2, 3))
    play([8, 9, 10, 11])
    bs, got = stream(e.words()), []
    for i in range(0, len(bs), 4):
        g = number(bs[i:i + 4], True)
        p = g ^ g >> 1 ^ g >> 2 ^ g >> 3
        if not got or got[-1] != str(p):
            got.append(str(p))
    return got[:len(says)], says


def dmx512(e, play, says):
    """A lamp: the byte whose stop bit is low is the break before a new round"""
    e.ear("""
        .wrap_target
            wait fall l0 resync     ; 8 ticks to a bit of 4 us
            ld x 8
            nop [7]
            nop
        k:  in l0 [6]               ; eight bits and the stop bit
            jmp x-- k
        .wrap""", 500, rx_bits=9, lsb=True)
    play([8])
    got, n = [], 0
    for w in e.words():
        if w >> 8 == 0:
            got, n = got + ["Break"], 0
        else:
            got, n = got + [f"Channel {n}" if n else "Start code", f"{w & 255} / 0x{w & 255:x}"], n + 1
    return got, says


def st7735(e, play, says):
    """The display: eight bits at the rise of the clock, and with the last one it looks whether they are a command"""
    e.ear("""
        .wrap_target
            ld x 7
        k:  wait rise l0
            in l1
            jmp x-- k
            in l2
        .wrap""", 16.7, lanes=(0, 1, 3), rx_bits=9)
    play([8, 9, 10, 11])
    w = e.words()
    return [f"{x >> 1:02X}" for dc in (0, 1) for x in w if x & 1 == dc], says


def stepper_motor(e, play, says):
    """The motor counts steps and looks at the direction. sigrok reports a step when the next one comes, so it leaves out the last"""
    e.ear(".wrap_target\nwait rise l0\nin l1\n.wrap", 100, lanes=(0, 1), rx_bits=1)
    play([8, 9])
    pos, got = 0, []
    for w in e.words():
        pos += 1 if w else -1
        got.append(f"{pos} steps")
    return got[:-1], says


def flexray(e, play, says):
    """10 Mbit/s. A 1 and a 0 before every byte set the clock; when the 1 is missing, the frame is over"""
    from round4 import crc
    e.ear("\n".join(["f: wait fall l0", "wait rise l0", ".wrap_target", "wait fall l0 resync", "nop [6]", "nop"] + ["in l0 [5]"] * 7 +
                    ["in l0 [4]", "jmp !pin l0 f", ".wrap"]), 16.667)
    play([8])
    bs, got = stream(e.words()), []
    while bs:
        size = number(bs[16:23])
        n = 40 + 16 * size
        head, body, tail = bs[:40], bs[40:n], bs[n:n + 24]
        ok = lambda good: "OK" if good else "bad"  # noqa: E731
        hc = number(head[23:34])
        got += ["Transmission start sequence", f"Reserved bit: {head[0]}", f"Payload preamble indicator: {head[1]}",
                f"Null frame indicator: {'data' if head[2] else 'null'} frame", f"Sync frame indicator: {head[3]}", f"Startup frame indicator: {head[4]}",
                f"Frame ID: {number(head[5:16])}", f"Payload length: {size}", f"Header CRC: 0x{hc:X} ({ok(crc(head[3:23], 0x385, 11, 0x1A) == hc)})",
                f"Cycle: {number(head[34:40])}", *[f"Data byte {i // 8}: 0x{number(body[i:i + 8]):02x}" for i in range(0, len(body), 8)],
                f"Frame CRC: 0x{number(tail):X} ({ok(crc(bs[:n], 0x5D6DCB, 24, 0xFEDCBA) == number(tail))})", "Frame end sequence", "Channel idle delimiter"]
        bs = bs[n + 24:]
    return got, says


# Name -> how far the sender's clock may be off. A clock on a wire of its own can be slower or faster without harm
EARS = {tlc5620: 0.1, tdm_audio: 0.03, wiegand: 0.2, ook: 0.05, qi: 0.04, graycode: 0.1, dmx512: 0.03, st7735: 0.02, em4100: 0.05, stepper_motor: 0.2,
        ir_rc6: 0.05, usb_power_delivery: 0.05, rc_encode: 0.15, ir_nec: 0.08, flexray: 0.0015, i2s: 0.1, ir_rc5: 0.08}
EARS = {f.__name__: (f, off) for f, off in EARS.items()}


def one(job):
    name, seed, spoiled = job
    t = time.time()
    f, off = EARS[name]
    try:
        return hear(name, seed, f, off, spoiled, t)
    except Exception:
        return name, seed, 0, off, [(1, 0, True, traceback.format_exc()[-600:])], time.time() - t


def hear(name, seed, f, off, spoiled, t):
    b = Bench(f"{name} {seed}")
    run.HAVE[name](b)
    assert all(g == w for g, w in b.results), "sigrok does not read what was sent"
    says = b.results[0][0]
    if name == "st7735":                            # ask again which bytes are commands and which are data
        says = [x for k in ("command", "data") for x in b.sigrok("st7735", dict(cs=10, clk=8, mosi=9, dc=11), "st7735=" + k, 10)]
    lose = run.lose_a_pulse(name, seed) if spoiled else lambda pins, wires: pins
    out = []
    for speed in (1, 1 - off, 1 + off):
        e = Ear(f"ear {name} {seed} {speed}")
        got, want = f(e, lambda wires, times=1: e.play(lose(b.pins, dict(enumerate(wires))), wires, speed, times), says)
        bad = got != want
        why = next(((x, y) for x, y in zip(got, want) if x != y), (len(got), len(want))) if bad else ""
        out.append((speed, len(want), bad, why))
    return name, seed, max(e.programs.values()), off, out, time.time() - t


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("names", nargs="*", default=list(EARS))
    a.add_argument("--seeds", type=int, default=1)
    a.add_argument("--first", type=int, default=1)
    a.add_argument("--jobs", type=int)
    a.add_argument("--spoil", action="store_true", help="control: one pulse is lost, so the listener should not hear what was sent")
    a = a.parse_args()
    fails = 0
    with multiprocessing.Pool(a.jobs) as p:
        for name, seed, size, off, out, t in p.imap(one, [(n, s, a.spoil) for s in range(a.first, a.first + a.seeds) for n in a.names]):
            fails += any(bad for _, _, bad, _ in out)
            print(f"{name:18} seed {seed}, {size} instructions, {out[0][1]} lines:",
                  ", ".join(f"at {speed:g} " + (f"WRONG {why}" if bad else "ok") for speed, _, bad, why in out) + f", {t:.0f} s", flush=True)
    raise SystemExit(f"{fails} failed" if fails else 0)
