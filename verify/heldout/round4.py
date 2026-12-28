"""The last nine of draw.py: t55xx flexray sda2506 i2s lpc ir_rc5 pwm am230x ac97. Same rules as round1.py."""

import runpy

from bench import UIO, UO
from round1 import bits, word
from round3 import low_first, packed

LISTS = "/usr/share/libsigrokdecode/decoders/ir_rc5/lists.py"      # sigrok prints the names of RC-5 devices and keys


# ---------------------------------------------------------------- T55xx: writing an RFID tag by switching its field off and on
def t55xx(b):
    """The coil is driven at 125 kHz. A gap of 34 cycles ends every bit; 24 cycles of field before it are a 0, 56 are a 1."""
    b.engine(0, """
            set l0=0
        .wrap_target
        i:  nop side 1 [3]          ; the field while there is nothing to say; a tick is 1 us, a cycle 8
            nop side 0 [2]
            jmp !txavail i
            jmp g
        b:  ld x 23
        c:  nop side 1 [3]
            nop side 0 [2]
            jmp x-- c
            out l1 tsr
            ld x 31
            jmp !pin l1 g
        o:  nop side 1 [3]
            nop side 0 [2]
            jmp x-- o
        g:  ld y 33
        s:  nop [6]
            jmp y-- s
            jmp txavail b
        .wrap""", tick=1000, out={0: UO, 1: UO + 1}, start={0: 0}, bits=2)
    b.record()
    b.go(0)
    b.wait(1500)
    want = []
    for kind in b.rng.sample(["write", "write", "password", "reset"], 4):
        op = b.rng.choice([2, 3]) if kind != "reset" else 0
        lock, data, addr, key = b.rng.randrange(2), b.rng.randrange(1 << 32), b.rng.randrange(8), b.rng.randrange(1 << 32)
        frame = bits(op, 2)
        want.append(f"Opcode: {op:02b}")
        if kind == "password":
            frame += bits(key, 32)
            want.append(f"Password: {key:X}")
        if kind != "reset":
            frame += [lock] + bits(data, 32) + bits(addr, 3)
            want += [f"Lock: {lock}", f"Data: {data:X}", f"Addr: {addr}"]
        b.send((0, packed(frame, 2)))
        b.drained(0)
        b.wait(3000)
    b.expect("t55xx", dict(data=UO), "t55xx=opcode:lock:data:password:address", 500, want)


# ---------------------------------------------------------------- FlexRay: 10 Mbit/s between the control units of a car
def crc(bs, poly, n, reg):
    for x in bs:
        reg = (reg << 1 ^ (poly if reg >> (n - 1) & 1 ^ x else 0)) & (1 << n) - 1
    return reg


def flexray(b):
    """The program makes the start, the 10 before every byte and the end; the host works out the two checksums."""
    b.engine(0, "\n".join([".wrap_target", "wait txavail", "set l0=0 [7]", "nop [1]", "set l0=1 [1]",
                           "b: set l0=1 [1]", "set l0=0 [1]", *["out l0 tsr [1]"] * 7, "out l0 tsr", "jmp txavail b",
                           "set l0=0 [1]", "set l0=1 [7]", "nop [7]", "nop [7]", ".wrap"]),
             tick=50, out={0: UO}, bits=8)
    b.record()
    b.go(0)
    want, marks = [], []
    for size in b.rng.sample(range(16), 3) + [0]:
        ppi, null = b.rng.choice([(0, 0), (0, 1), (1, 1)])
        sync, startup = b.rng.choice([(0, 0), (1, 0), (1, 1)])
        ident, cycle, data = b.rng.randrange(1, 2048), b.rng.randrange(64), [b.rng.randrange(256) for _ in range(2 * size)]
        checked = [sync, startup] + bits(ident, 11) + bits(size, 7)
        head = crc(checked, 0x385, 11, 0x1A)
        frame = [0, ppi, null] + checked + bits(head, 11) + bits(cycle, 6) + [x for v in data for x in bits(v, 8)]
        tail = crc(frame, 0x5D6DCB, 24, 0xFEDCBA)
        words = packed(frame + bits(tail, 24), 8)
        b.pump(words)                                   # from memory: an empty queue ends the frame
        b.go(pump=True)
        b.wait(len(words) + 20)
        marks += ["1", "0"] * len(words)
        want += ["Transmission start sequence", "Reserved bit: 0", f"Payload preamble indicator: {ppi}",
                 f"Null frame indicator: {'data' if null else 'null'} frame", f"Sync frame indicator: {sync}",
                 f"Startup frame indicator: {startup}", f"Frame ID: {ident}", f"Payload length: {size}", f"Header CRC: 0x{head:X} (OK)",
                 f"Cycle: {cycle}", *[f"Data byte {i}: 0x{v:02x}" for i, v in enumerate(data)], f"Frame CRC: 0x{tail:X} (OK)",
                 "Frame end sequence", "Channel idle delimiter"]
    b.expect("flexray", dict(channel=UO), "flexray=tss:reserved-bit:ppi:null-frame:sync-frame:startup-frame:id:length:header-crc:cycle:"
             "data-byte:frame-crc:cid-delimiter:cid:warnings:cas:dts", 10, want)
    b.expect("flexray", dict(channel=UO), "flexray=bss", 10, marks)     # the 10 before each byte: sigrok shows it and does not judge it


# ---------------------------------------------------------------- SDA 2506: the 1-Kbit memory of old television sets
def sda2506(b):
    """Engine 0 is the set, engine 1 the memory chip. Data goes low bit first; CE# low starts what was asked for."""
    clk, ce, data, chip = UO, UO + 1, UIO, UIO + 1
    b.ties = [(data, chip)]
    b.engine(0, """
            set l0=0 l1=1 l2=1
        .wrap_target
            wait txavail
            ld x 15
        k:  out l1 tsr side 0       ; eight bits of data, seven of address, the control bit
            nop side 1 [1]
            jmp x-- k
            out l1 tsr side 0 [1]   ; when CE# falls, 0 is a write and 1 an erase
            out l3 tsr
            set l2=0 [1]
            jmp pin l3 read
            ld y 255                ; 11.5 ms to write a cell
        p:  nop [7]
            jmp y-- p
            jmp e
        read: set l1=1
            ld x 7
        r:  nop side 1 [1]
            nop side 0 [1]
            in l1
            jmp x-- r
        e:  set l2=1 [3]
            set l1=1
        .wrap""", tick=5000, out={0: clk, 1: data, 2: ce, 3: UO + 2}, od=(1,), start={0: 0}, bits=9, rx_bits=8, lsb=True, autopush=True)
    b.engine(1, """
        .wrap_target
            wait fall l2
        w:  jmp pin l2 done         ; selected without a clock: a write
            jmp !pin l0 w
            ld y 7
        r:  wait fall l0
            out l1 tsr
            jmp y-- r
            wait high l2
            set l1=1
        done: nop
        .wrap""", tick=100, out={1: chip}, read={0: clk, 2: ce}, od=(1,), bits=8, lsb=True)
    b.record()
    b.go(0, 1)
    b.listen = 0
    want, replies = [], []
    for kind in b.rng.sample(["read", "read", "read", "write", "erase", "write"], 6):
        addr, v = b.rng.randrange(128), b.rng.randrange(256)
        read, level = int(kind == "read"), int(kind != "write")
        frame = low_first(0 if kind == "read" or kind == "erase" else v, 8) + low_first(addr, 7) + [1 - read, level, read]
        if read:
            b.send((1, [v]))
            replies.append(v)
        b.send((0, [sum(x << i for i, x in enumerate(frame[k:k + 9])) for k in (0, 9)]))
        b.drained(0)
        b.idle(13000)
        want += [f"addr: {addr:02X}", f"CB: {1 - read:02X}"]
        want += {"read": [f"read: {addr:02X}", "read", f"{v:02X}"], "write": [f"data: {v:02X}", f"Write to {addr:02X}: {v:02X}"],
                 "erase": [f"Erase: {addr:02X}"]}[kind]
    b.expect("sda2506", dict(clk=clk, d=data, ce=ce), "sda2506=data:cmd:warnings", 1000, want)
    b.results.append((b.heard, replies))


# ---------------------------------------------------------------- I2S: stereo sound, 48 kHz, 16 bits
def i2s(b):
    """Four ticks a bit. The word select changes one bit before the word it belongs to."""
    half = """
            out l1 tsr side 0
            ld x 13
            nop side 1 [1]
        k{0}: out l1 tsr side 0 [1]
            nop side 1
            jmp x-- k{0}
            out l1 tsr side 0
            set l2={0}
            nop side 1 [1]"""
    b.engine(0, "nop side 0 [1]\nnop side 1 [1]\n.wrap_target" + half.format(1) + half.format(0) + "\n.wrap",
             tick=1e9 / (48000 * 128), out={0: UO, 1: UO + 1, 2: UO + 2}, start={0: 0, 1: 0, 2: 0})
    data = [b.rng.randrange(65536) for _ in range(200)]
    b.pump(data)
    b.record()
    b.go(pump=True)
    b.wait(5)
    b.go(0)
    b.wait(100 / 0.048 + 20)
    b.expect("i2s", dict(sck=UO, ws=UO + 2, sd=UO + 1), "i2s=left:right:warnings", 20,
             [f"{('Left', 'Right')[i & 1]} channel: {v:08x}" for i, v in enumerate(data)])


# ---------------------------------------------------------------- LPC: how a PC reaches its firmware and its old ports
def lpc(b):
    """Four data wires with both ends on them: engine 0 is the PC, engine 2 the peripheral, engine 1 the clock and LFRAME#.
    The clock is 3 MHz where the standard has 33: at 60 MHz an engine that sets four wires one by one cannot do that.
    sigrok's decoder wants the START value for one clock more than LFRAME# is low, and the order of a read."""
    clk, frame, host, dev = UO, UO + 1, UIO, UIO + 4
    b.ties = [(host + i, dev + i) for i in range(4)]
    side = "\n".join([".wrap_target", "wait fall l0", *[f"out l{i} tsr" for i in range(4)], ".wrap"])
    for e, pins in (0, host), (2, dev):
        b.engine(e, side, tick=16.7, out={i: pins + i for i in range(4)}, read={0: clk}, od=(0, 1, 2, 3), lsb=True)
    b.engine(1, """
        .wrap_target
            out l1 tsr side 0
            nop side 1
        .wrap""", tick=166.7, out={0: clk, 1: frame})
    b.record()
    b.go(0, 1, 2)
    pc, peripheral, low, want = [15], [15], [1], []
    for _ in range(12):
        n = b.rng.choice([4, 8])
        addr, v = b.rng.randrange(1 << 4 * n), b.rng.randrange(256)
        hold = b.rng.randrange(1, 4)                                    # LFRAME# may stay low for more than one clock
        mine = [0] * (hold + 1) + [{4: 0, 8: 4}[n]] + [addr >> 4 * i & 15 for i in reversed(range(n))] + [15, 15]
        rest = [15] * b.rng.randrange(1, 4)
        pc += mine + [15] * 5 + rest
        peripheral += [15] * len(mine) + [0, v & 15, v >> 4, 15, 15] + rest
        low += [0] * hold + [1] * (len(mine) - hold + 5 + len(rest))
        want += ["Start of cycle for a target"] * hold + [f"Cycle type: {'I/O' if n == 4 else 'Memory'} read", f"Address: 0x{addr:0{n}x}",
                 "TAR, cycle 0: 1111", "TAR, cycle 1: 1111", "SYNC, cycle 0: 0000", f"DATA: 0x{v:02x}", "TAR, cycle 0: 1111", "TAR, cycle 1: 1111"]
    pad = -len(low) % 16
    pc, peripheral, low = pc + [15] * pad, peripheral + [15] * pad, low + [1] * pad
    four = lambda q, k: [sum(x << 4 * i for i, x in enumerate(q[j:j + 4])) for j in range(k, k + 16, 4)]  # noqa: E731
    for k in range(0, len(low), 16):
        b.send((0, four(pc, k)), (2, four(peripheral, k)))
        b.send((1, [word(low[k:k + 16])]))
    b.drained(1)
    b.wait(10)
    b.expect("lpc", dict(lframe=frame, lclk=clk, **{f"lad{i}": host + i for i in range(4)}),
             "lpc=warnings:start:cycle-type:addr:tar1:sync:data:tar2", 20, want)


# ---------------------------------------------------------------- RC-5: Philips remote controls
def ir_rc5(b):
    names = runpy.run_path(LISTS)
    b.engine(0, "\n".join([".wrap_target", "wait txavail", *["out l0 tsr"] * 14, "set l0=0 [7]", "nop [7]", ".wrap"]),
             tick=889000, out={0: UO}, start={0: 0}, bits=7, tx="manchester")
    b.record()
    b.go(0)
    want = []
    for i in range(4):
        addr = b.rng.choice([0, 5, 6, b.rng.randrange(32)])
        cmd = b.rng.randrange(64)
        b.send((0, [3 << 5 | (i & 1) << 4 | addr >> 1, (addr & 1) << 6 | cmd]))
        b.drained(0)
        b.wait(45000)
        keys = names["command"]["VCR" if addr in (5, 6) else "TV"]
        want += ["Startbit1: 1", "Startbit2: 1", f"Togglebit: {i & 1}", f"Address: {addr} ({names['system'].get(addr, ['Unknown'])[0]})",
                 f"Command: {cmd} ({keys.get(cmd, ['Unknown'])[0]})"]
    b.expect("ir_rc5:polarity=active-high", dict(ir=UO), "ir_rc5=startbit1:startbit2:togglebit-0:togglebit-1:address:command", 10000, want)


# ---------------------------------------------------------------- PWM: a new pulse width in every period
def pwm(b):
    """An engine has no way from the message to a counter but through a wire: it says the numbers on lane 1 and hears them itself."""
    b.engine(0, """
        .wrap_target
            ld x 7
        a:  out l1 tsr [1]
            in l1
            jmp x-- a
            ld y rx                 ; how long low
            ld x 7
        b:  out l1 tsr [1]
            in l1
            jmp x-- b
            ld x rx                 ; how long high
            set l0=1
        h:  jmp x-- h
            set l0=0
        w:  jmp y-- w
        .wrap""", tick=100, out={0: UO, 1: UO + 1}, start={0: 0})
    high = [b.rng.randrange(255) for _ in range(120)]
    b.pump([254 - v << 8 | v for v in high])
    b.record()
    b.go(0, pump=True)
    b.wait(120 * 32.6 + 50)
    b.expect("pwm", dict(data=UO), "pwm=duty-cycle:period", 100, [x for v in high[:-1] for x in (f"{(v + 2) / 326 * 100:f}%", "32.6 μs")])


# ---------------------------------------------------------------- AM2302: a thermometer and hygrometer on one wire
def am230x(b):
    """Engine 0 asks and reads, engine 1 is the sensor."""
    wire, sensor = UIO, UIO + 1
    b.ties = [(wire, sensor)]
    b.engine(0, """
        .wrap_target
            pull block
            set l0=0                ; 1 ms: are you there?
            ld x 99
        s:  nop
            jmp x-- s
            set l0=1
            wait fall l0
            wait fall l0
            ld x 39
        r:  wait rise l0 resync     ; high for 30 us is a 0, for 70 us a 1
            nop [7]
            in l0
            jmp x-- r
        .wrap""", tick=5000, out={0: wire}, od=(0,), rx_bits=8, autopull=False, autopush=True)
    b.engine(1, """
        .wrap_target
            wait fall l0
            wait rise l0
            nop [5]
            set l0=0 [7]
            nop [7]
            set l0=1 [7]
            nop [6]
            ld y 39
        b:  set l0=0 [7]
            out l1 tsr [1]
            set l0=1 [3]
            jmp !pin l1 z
            nop [7]
        z:  jmp y-- b
            set l0=0 [7]
            nop [1]
            set l0=1
        .wrap""", tick=5000, out={0: sensor, 1: UO}, od=(0,), bits=10)
    b.record()
    b.go(0, 1)
    b.listen = 0
    want, said = [], []
    for _ in range(5):
        h, t, cold = b.rng.randrange(1001), b.rng.randrange(1, 800), b.rng.randrange(2)
        data = [h >> 8, h & 255, cold << 7 | t >> 8, t & 255]
        data.append(sum(data) & 255)
        said += data
        b.send((1, packed([x for v in data for x in bits(v, 8)], 10)))
        b.send((0, [0]))
        for _ in range(9):
            b.idle(1000)                                # five bytes come and the queue holds four
        B = [f"Byte: 0x{v:02x}" for v in data]
        want += ["Start", "Response", *B[:2], f"Humidity: {h / 10:.1f} %", *B[2:4], f"Temperature: {-t / 10 if cold else t / 10:.1f} °C", B[4],
                 "Checksum: OK", "End"]
    b.expect("am230x:device=am230x/rht", dict(sda=wire), "am230x=start:response:end:byte:humidity:temperature:checksum", 1000, want)
    b.results.append((b.heard, said))


# ---------------------------------------------------------------- AC'97: the sound chip of a PC
def ac97(b):
    """12.288 MHz, the real speed: 1.2 clocks a tick, four ticks a bit. Engine 0 is the clock and the data, engine 1 the frame signal."""
    tick = 1e9 / (12.288e6 * 4)
    b.engine(0, """
            nop side 1 [1]          ; two clocks to begin with, the frame signal rises in the second
            nop side 0 [1]
            nop side 1 [1]
            nop side 0 [1]
        .wrap_target
            out l1 tsr side 1 [1]
            nop side 0 [1]
        .wrap""", tick=tick, out={0: UO, 1: UO + 1}, start={0: 0, 1: 0})
    b.engine(1, """
            nop [4]
        .wrap_target
            set l0=1 [7]            ; 16 bits high
            ld x 54
        h:  jmp x-- h
            set l0=0 [7]            ; 240 low
            ld x 236
        l:  nop [2]
            jmp x-- l
            nop [2]
        .wrap""", tick=tick, out={0: UO + 2}, start={0: 0})
    want, stream = [], []
    for _ in range(30):
        ready, valid, codec = 1, b.rng.randrange(1 << 12), b.rng.randrange(4)
        want += [f"READY: {ready}", f"VALID: {valid:3x}", f"CODEC: {codec}"]
        stream += [ready] + bits(valid, 12) + [0] + bits(codec, 2)
        for slot in range(1, 13):
            v = 0
            if valid >> (12 - slot) & 1:
                if slot == 1:
                    read, addr = b.rng.randrange(2), 2 * b.rng.randrange(64)
                    v = read << 19 | addr << 12
                    want += ["READ" if read else "WRITE", f"ADDR: {addr:2x}"]
                elif slot == 2:
                    v = b.rng.randrange(1 << 16) << 4
                    want.append(f"DATA: {v >> 4:4x}")
                else:
                    v = b.rng.randrange(1 << 20)
                    want.append(f"{v:05x}")
            stream += bits(v, 20)
    b.pump(packed(stream))
    b.record()
    b.go(pump=True)
    b.wait(5)
    b.go(0, 1)
    b.wait(30 / 0.048 + 5)
    slots = ["tag", "cmd-addr", "cmd-data", *[f"{i:02}" for i in range(3, 12)], "io-ctrl"]
    b.expect("ac97", dict(sync=UO + 2, clk=UO, out=UO + 1), "ac97=" + ":".join(f"slot-out-{s}" for s in slots) + ":warning:error", 5, want)
