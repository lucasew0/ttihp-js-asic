"""The first dozen of draw.py: ieee488 cec dali tlc5620 gpib mcs48 tdm_audio swim wiegand z80 ook iec.

Each function loads programs, hands over the message (never a picture of the wire) and says with `b.expect` what sigrok
must read on the pins: decoder, wires, what to show, ns per sample, the lines."""

from bench import HIGH, UIO, UO, R

FAR = UIO + 4                   # an output pin listens to one engine, so the other end of a wire gets a pin of its own


def bits(value, n):
    return [value >> (n - 1 - i) & 1 for i in range(n)]


def word(bs):
    v = 0
    for b in bs:
        v = v << 1 | b
    return v


def parity(v):
    return bin(v).count("1") & 1


# ---------------------------------------------------------------- TLC5620: four digital-to-analogue converters
def tlc5620(b):
    b.engine(0, """
            set l0=0 l1=0 l2=1 l3=1
        .wrap_target
            ld y 3
        w:  pull block
            ld x 10
        k:  out l1 tsr side 1       ; data moves while the clock is high, the converter reads at the fall
            nop side 0
            jmp x-- k
            set l2=0 [1]            ; LOAD
            set l2=1
            jmp y-- w
            set l3=0 [1]            ; LDAC: all four change together
            set l3=1
        .wrap""", tick=500, out={0: UO, 1: UO + 1, 2: UO + 2, 3: UO + 3}, bits=11, autopull=False, start={0: 0, 1: 0})
    b.record()
    b.go(0)
    want, words, name = [], [], "ABCD"
    for _ in range(4):
        last = {}
        for ch in b.rng.sample(range(4), 4):
            gain, v = b.rng.randrange(2), b.rng.randrange(256)
            words.append(ch << 9 | gain << 8 | v)
            volts = f"{3.3 * (v / 256) * (gain + 1):.2f}V"
            last[ch] = volts
            want += [f"DAC select: DAC{name[ch]}", f"Gain: x{gain + 1}", f"DAC value: {v}", f"Setting DAC{name[ch]} register value to {volts}"]
        want += ["Updating voltages: " + " ".join(f"DAC{name[c]}={last[c]}" for c in range(4))]
    b.send((0, words))
    b.drained(0)
    b.wait(60)
    b.expect("tlc5620", dict(clk=UO, data=UO + 1, load=UO + 2, ldac=UO + 3),
             "tlc5620=dac-select:gain:value:reg-write:voltage-update-all:invalid-cmd", 50, want)


# ---------------------------------------------------------------- TDM audio: eight channels of 16 bits at 48 kHz, from memory
def tdm_audio(b):
    b.engine(0, """
            set l0=0 l2=1 [3]       ; one clock with the frame signal, before the first bit
            nop side 1 [1]
        .wrap_target
            out l1 tsr side 0
            set l2=0
            nop side 1 [1]
            out l1 tsr side 0
            ld x 124
            nop side 1 [1]
        k:  out l1 tsr side 0 [1]
            nop side 1
            jmp x-- k
            out l1 tsr side 0       ; the last bit of a frame announces the next frame
            set l2=1
            nop side 1 [1]
        .wrap""", tick=1e9 / (48000 * 128 * 4), out={0: UO, 1: UO + 1, 2: UO + 2}, start={0: 0, 1: 0, 2: 0})
    frames = 40
    data = [b.rng.randrange(65536) for _ in range(8 * frames)]
    b.pump(data)
    b.record()
    b.go(pump=True)
    b.wait(5)
    b.go(0)
    b.wait(frames / 0.048 + 2)
    b.expect("tdm_audio", dict(clock=UO, frame=UO + 2, data=UO + 1), "tdm_audio", 10,
             [f"Channel {i % 8 + 1}: {v:04x}" for i, v in enumerate(data)])


# ---------------------------------------------------------------- Wiegand: a card reader, 26 bits
def wiegand(b):
    b.engine(0, """
            set l0=1 l1=1
        .wrap_target
        k:  out l0 tsr              ; both lanes at once, opposite levels: a 0 pulls D0, a 1 pulls D1
            set l0=1 l1=1 [7]
            nop [7]
            nop [7]
            nop [7]
            nop [5]
            jmp txavail k
            ld x 40                 ; pause between two cards
        p:  nop [7]
            jmp x-- p
        .wrap""", tick=50000, out={0: UO, 1: UO + 1}, bits=13, ss=R.SS_DIFF)
    b.record()
    b.go(0)
    want = []
    for _ in range(4):
        site, card = b.rng.randrange(256), b.rng.randrange(65536)
        v = site << 16 | card
        v = parity(v >> 12) << 25 | v << 1 | parity(v & 0xFFF) ^ 1
        b.send((0, [v >> 13, v & 0x1FFF]))
        b.wait(90000)
        want.append(f"26 bits {v:026b}")
    b.expect("wiegand:bitwidth_ms=4", dict(d0=UO, d1=UO + 1), "wiegand=state", 20000, want)


# ---------------------------------------------------------------- DALI: a controller and a lamp on one wire
def dali(b):
    te = 1e9 / 2400
    b.ties = [(UIO, FAR)]
    line = dict(od=(0,), tx="manchester")
    b.engine(0, "\n".join(["set l0=1", ".wrap_target", "pull block", "set l0=0", "set l0=1", *["out l0 tsr"] * 16, "set l0=1", "ld x 6",
                           "k: nop [7]", "jmp x-- k", ".wrap"]), te, out={0: UIO}, autopull=False, **line)
    b.engine(1, "\n".join(["""
            set l0=1
        .wrap_target
        idle: clr rx reflex
            wait fall l0 resync     ; half mode: the ticks fall in the middle of the half bits
            nop [1]
            ld x 15
        """, "r: in l0", "jmp x-- r", "jmp !reflex idle", "nop [7]", "nop [2]", "pull block", "set l0=0", "set l0=1",
                           *["out l0 tsr"] * 8, "set l0=1 [3]", ".wrap"]),
             te, out={0: FAR}, bits=8, autopull=False, autopush=True, ss=R.SS_DPLL_HALF, **line)
    b.write(R.eng(1, R.E_REFLEX), R.reflex(16, 0xFF, 0x90, 0))
    b.record()
    b.go(0, 1)
    b.wait(3000)
    want, heard = [], []
    for query in (0, 1, 0, 1, 1):
        addr = b.rng.randrange(64) << 1 | query
        cmd = 0x90 if query else b.rng.randrange(1, 255)
        if query:
            back = b.rng.randrange(256)
            b.send((1, [back]))
        b.send((0, [addr << 8 | cmd]))
        b.wait(te / 1000 * 110)
        heard += b.received(1)
        want += ["Startbit: 1", f"Raw data: {addr:02X}", f"Raw data: {cmd:02X}"] + (["Startbit: 1", f"Reply: {back:02X}"] if query else [])
    got = [f"Raw data: {x:02X}" for w in heard for x in (w >> 8, w & 255)]
    assert got == [w for w in want if w.startswith("Raw")], f"the lamp heard {got}"
    b.expect("dali", dict(dali=UIO), "dali=raw", 10000, want)


# ---------------------------------------------------------------- HDMI CEC: a television and a player, with acknowledge
def cec(b):
    b.ties = [(UIO, FAR)]
    line = dict(tick=300000, od=(0,), autopull=False)
    b.engine(0, """
            set l0=1
        .wrap_target
            pull block
            set l0=0 [7]            ; start: 3.6 ms low, 4.5 ms in all
            nop [3]
            set l0=1 [1]
        m:  ld x 7
        k:  set l0=0 [1]            ; a bit is 2.4 ms, low for 0.6 ms (1) or 1.5 ms (0)
            out l0 tsr [2]
            set l0=1 [1]
            jmp x-- k
            set l0=0 [1]            ; end of message?
            out l0 tsr [1]
            jmp !pin l0 more
            set l0=1 [2]
            set l0=0 [1]            ; the other side acknowledges
            set l0=1 [5]
            ld x 6
        g:  nop [7]
            jmp x-- g
        .wrap
        more: set l0=1 [2]
            set l0=0 [1]
            set l0=1 [2]
            pull block
            jmp m""", out={0: UIO}, bits=9, **line)
    me = 4
    b.engine(1, """
            set l0=1
        idle: clr rx reflex
            wait fall l0 resync
            nop [6]
            jmp pin l0 idle         ; still low after 2.4 ms: a start
        y:  ld x 7
        k:  wait fall l0 resync
            nop [1]
            in l0
            jmp x-- k
            wait fall l0 resync
            nop [1]
            in l0                   ; the ninth: end of message
            jmp pin l0 last
            jmp !reflex idle        ; not for me
            wait fall l0 resync
            set l0=0 [3]
            set l0=1
            jmp y
        last: jmp !reflex idle
            wait fall l0 resync
            set l0=0 [3]
            set l0=1
            jmp idle""", out={0: FAR}, rx_bits=9, autopush=True, **line)
    b.write(R.eng(1, R.E_REFLEX), R.reflex(8, 0x0F, me, 0))
    b.record()
    b.go(0, 1)
    b.wait(3000)
    b.listen = 1
    want, sent = [], []
    for dst, body in ((me, [0x36]), (me, [0x44, b.rng.randrange(256)]), (9, []), (me, [0x46]), (me, [b.rng.randrange(256) for _ in range(5)])):
        msg = [dst] + body
        b.send((0, [v << 1 | (i == len(msg) - 1) for i, v in enumerate(msg)]))
        b.drained(0)
        b.wait(60000)
        sent += [v << 1 | (i == len(msg) - 1) for i, v in enumerate(msg)] if dst == me else [dst << 1 | 1]
        want += ["ACK" if dst == me else "NACK"] * len(msg) + [":".join(f"{v:02x}" for v in msg)]
    b.heard += b.received(1)
    assert b.heard == sent, f"the player heard {b.heard}, not {sent}"
    b.expect("cec", dict(cec=UIO), "cec=ack:nack:frames:warnings", 20000, want)


# ---------------------------------------------------------------- On-off keying: an Oregon Scientific v3 weather sensor
def ook(b):
    b.engine(0, """
            set l0=0
        .wrap_target
            out l0 tsr
        .wrap""", tick=1e9 / 2048, out={0: UO}, start={0: 0}, tx="manchester", manchester_thomas=True)
    b.record()
    b.go(0)
    b.wait(3000)
    want = []
    for _ in range(2):                               # 24 ones, the sync nibble, 17 random nibbles, zeros; low bit first
        body = [1] * 24 + [0, 1, 0, 1] + [b.rng.randrange(2) for _ in range(67)] + [1]
        b.send((0, [word(body[i:i + 16]) for i in range(0, 96, 16)]))
        b.drained(0)
        b.wait(60000)
        want += [str(x) for x in body]
    b.expect("ook:preamble=1111", dict(data=UO), "ook=1111:info", 10000, want)


# ---------------------------------------------------------------- Commodore's serial bus: a talker and a listener
IEC_PINS = dict(data=UIO, clk=UIO + 1, atn=UIO + 2)


def iec_bus(b, message):
    b.ties = [(UIO, FAR)]
    b.engine(0, """
            set l0=1 l1=0 l2=1
        .wrap_target
            pull block
            out l2 tsr [2]          ; ATN: a command
            wait low l0             ; a listener is there
            out l3 tsr              ; the last byte? (kept on a spare pin)
            set l1=1                ; ready to send
            wait high l0 resync     ; ready for data
            jmp pin l3 go
            wait low l0             ; EOI: say nothing until the listener has noticed
            wait high l0 resync
        go: nop [1]
            ld x 7
        k:  set l1=0
            out l0 tsr [2]
            set l1=1 [2]
            jmp x-- k
            set l1=0 l0=1
            wait low l0 [4]         ; taken
        .wrap""", tick=20000, out={0: UIO, 1: UIO + 1, 2: UIO + 2, 3: UO}, od=(0, 1, 2), bits=10, lsb=True, autopull=False)
    b.engine(1, """
            set l0=0
        .wrap_target
            wait high l1 resync
            set l0=1
            ld x 5
        t:  jmp !pin l1 go
            jmp x-- t
            set l0=0 [3]            ; silence for 200 us: EOI
            set l0=1
        go: ld x 7
        k:  wait rise l1
            in l0
            jmp x-- k
            wait low l1 [1]
            set l0=0
        .wrap""", tick=20000, out={0: FAR}, read={1: UIO + 1}, od=(0,), rx_bits=8, lsb=True, autopush=True, start={0: 0})
    b.record()
    b.go(0)
    b.wait(100)
    b.go(1)
    b.wait(100)
    heard = []
    for atn, eoi, v in message:
        b.send((0, [v << 2 | (not eoi) << 1 | (not atn)]))
        b.drained(0)
        b.wait(2600)
        heard += b.received(1)
    assert heard == [v for _, _, v in message], f"the listener heard {heard}"


def iec_message(b):
    name = [b.rng.randrange(0x41, 0x5B) for _ in range(8)]
    return ([(1, 0, 0x28), (1, 0, 0xF0)] + [(0, i == 7, v) for i, v in enumerate(name)] + [(1, 0, 0x3F), (1, 0, 0x28), (1, 0, 0x61)]
            + [(0, i == 5, b.rng.randrange(256)) for i in range(6)] + [(1, 0, 0x3F)])


def iec(b):
    m = iec_message(b)
    iec_bus(b, m)
    b.expect("iec", IEC_PINS, "iec=items", 2000, [f"{v:02X}" for _, _, v in m])
    b.expect("iec", IEC_PINS, "iec=eoi", 2000, ["EOI" if e else " " for _, e, _ in m])


# ---------------------------------------------------------------- IEEE-488: eight data lines and the three-wire handshake
def nibbles(vs, shift):
    """Four bytes to a word: this engine's four lanes of each, the first sent first."""
    return [word([x >> (shift + i) & 1 for x in vs[k:k + 4] for i in range(4)]) for k in range(0, len(vs), 4)]


def gpib_bus(b, message):
    data = """
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
        .wrap_target
            wait rise l0
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
        .wrap"""
    for e in (0, 1):
        b.engine(e, data, tick=50, out={i: UIO + 4 * e + i for i in range(4)}, read={0: UO}, inv=(0, 1, 2, 3), start={i: 0 for i in range(4)})
    b.engine(2, """
            set l0=1 l1=1 l2=1
        .wrap_target
            wait high l0            ; everyone is ready
            out l1 tsr
            out l2 tsr [7]
            nop [3]                 ; the lines settle for 2 us
            set l0=0
            wait high l1            ; everyone has it
            set l0=1
            nop [3]
        .wrap""", tick=200, out={0: UO, 1: UO + 1, 2: UO + 2}, read={0: UO + 3, 1: UO + 4}, bits=8)
    b.engine(3, """
            set l1=0
        .wrap_target
            set l0=1
            wait low l0
            set l0=0 [4]
            set l1=1
            wait high l0
            set l1=0 [2]
        .wrap""", tick=200, out={0: UO + 3, 1: UO + 4}, read={0: UO}, start={0: 0, 1: 0})
    assert len(message) % 4 == 0
    b.record()
    v = [x for _, _, x in message]
    flags = [word([1 - f for a, e, _ in message[k:k + 4] for f in (e, a)]) for k in range(0, len(message), 4)]
    b.go(0, 1, 3)
    b.wait(2)
    b.go(2)
    b.send((0, nibbles(v, 0)), (1, nibbles(v, 4)), (2, flags))
    b.drained(2)
    b.wait(60)


def gpib_message(b):
    text = [b.rng.randrange(0x20, 0x7F) for _ in range(26)] + [13, 10]
    return [(1, 0, 0x3F), (1, 0, 0x22), (1, 0, 0x45), (1, 0, 0x11)] + [(0, i == 27, v) for i, v in enumerate(text)] + [(1, 0, v) for v in (0x3F, 0x5F, 0x14, 0x3F)]


GPIB_PINS = dict(**{f"dio{i + 1}": UIO + i for i in range(8)}, dav=UO, eoi=UO + 1, atn=UO + 2, nrfd=UO + 3, ndac=UO + 4,
                 ifc=HIGH, srq=HIGH, ren=HIGH)


def gpib(b):
    m = gpib_message(b)
    gpib_bus(b, m)                                   # the decoder prints an item when the next one comes, so not the last
    b.expect("gpib", GPIB_PINS, "gpib=items", 100, [f"{v:02X}" for _, _, v in m[:-1]])
    b.expect("gpib", GPIB_PINS, "gpib=eoi", 100, ["EOI" if e else " " for _, e, _ in m[:-1]])


def ieee488_raw(message):
    return [f"/{v:02x}" if atn else f"{v:02x}" for atn, _, v in message]


def ieee488(b):
    """The decoder for both buses: the parallel one, then Commodore's serial one on a chip started afresh."""
    m = gpib_message(b)
    gpib_bus(b, m)
    b.expect("ieee488", GPIB_PINS, "ieee488=raw:warn", 100, ieee488_raw(m))
    b.restart()
    m = iec_message(b)
    iec_bus(b, m)
    b.expect("ieee488", dict(dio1=UIO, clk=UIO + 1, atn=UIO + 2), "ieee488=raw:warn", 2000, ieee488_raw(m))


# ---------------------------------------------------------------- MCS-48 program memory: address and data share eight lines
def mcs48(b):
    bus = """
        .wrap_target
            wait rise l0            ; ALE: the address
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
            wait fall l1            ; PSEN: the memory's answer
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
            wait rise l1
            nop
            set l0=1 l1=1 l2=1 l3=1
        .wrap"""
    for e in (0, 1):
        b.engine(e, bus, tick=33.4, out={i: UIO + 4 * e + i for i in range(4)}, read={0: UO + 4, 1: UO + 5}, od=(0, 1, 2, 3))
    b.engine(2, """
        .wrap_target
            wait rise l0
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
        .wrap""", tick=33.4, out={i: UO + i for i in range(4)}, read={0: UO + 4})
    b.engine(3, """
        .wrap_target
            pull block
            ld x 3                  ; a word: four fetches
        k:  set l0=1 [3]
            set l0=0 [5]
            set l1=0 [6]
            set l1=1 [5]
            jmp x-- k
        .wrap""", tick=100, out={0: UO + 4, 1: UO + 5}, autopull=False, start={0: 0})
    b.record()
    b.go(0, 1, 2)
    b.go(3)
    a = b.rng.randrange(0xC00) | 0xC0
    fetch = [(a + i & 0xFFF, b.rng.randrange(256)) for i in range(100)]
    low = [x for ad, d in fetch for x in (ad & 0xFF, d)]
    pairs = [nibbles(low, s) for s in (0, 4)]
    high = nibbles([ad >> 8 for ad, _ in fetch], 0)
    for k in range(25):                              # the strobes' word last, so the others never run dry
        b.send((0, pairs[0][2 * k:2 * k + 2]), (1, pairs[1][2 * k:2 * k + 2]), (2, [high[k]]))
        b.send((3, [0]))
        b.wait(12)
    wires = dict(ale=UO + 4, psen=UO + 5, **{f"d{i}": UIO + i for i in range(8)}, **{f"a{8 + i}": UO + i for i in range(4)})
    b.expect("mcs48", wires, "mcs48=romdata", 20, [f"{ad:04X}:{d:02X}" for ad, d in fetch])


# ---------------------------------------------------------------- Z80: every kind of bus cycle
def z80(b):
    data = """
        .wrap_target
            wait fall l0
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
        .wrap"""
    go = UO + 5
    for e in (0, 1):
        b.engine(e, data, tick=50, out={i: UIO + 4 * e + i for i in range(4)}, read={0: go})
    b.engine(2, """
        .wrap_target
            wait fall l3 resync
            out l0 tsr              ; M1
            out l1 tsr              ; MREQ
            out l2 tsr              ; RD
            out l3 tsr [3]          ; WR
            set l0=1 l1=1 l2=1 l3=1
        .wrap""", tick=282, out={i: UO + i for i in range(4)}, read={3: go})
    b.engine(3, """
        .wrap_target
            wait txavail
            out l0 tsr side 0       ; IORQ, and the start of a machine cycle for the others
            nop [6]
            nop side 1
            set l0=1 [1]
        .wrap""", tick=282, out={0: UO + 4, 1: go}, bits=4, ss=1)
    n = lambda: b.rng.randrange(256)  # noqa: E731
    code, want = [], []

    def ins(text, *cycles):
        code.extend(cycles)
        want.append(text)

    def h(v, w=2):
        s = f"{v:0{w}X}"
        return s if s[0].isdigit() else "0" + s
    for _ in range(4):
        i, j, k, m = n(), n(), n(), n()
        r = b.rng.randrange(8)
        some = [
            ("NOP", ("F", 0)), (f"LD A,{h(i)}h", ("F", 0x3E), ("R", i)), (f"LD HL,{h(j << 8 | i, 4)}h", ("F", 0x21), ("R", i), ("R", j)),
            (f"LD ({h(j << 8 | i, 4)}h),A|{k:02X}", ("F", 0x32), ("R", i), ("R", j), ("W", k)), (f"LD A,(HL)|{m:02X}", ("F", 0x7E), ("R", m)),
            (f"OUT ({h(i)}h),A|{k:02X}", ("F", 0xD3), ("R", i), ("O", k)), (f"IN A,({h(j)}h)|{m:02X}", ("F", 0xDB), ("R", j), ("I", m)),
            (f"PUSH BC|{i:02X}{j:02X}", ("F", 0xC5), ("W", i), ("W", j)), (f"RET|{j:02X}{i:02X}", ("F", 0xC9), ("R", i), ("R", j)),
            (f"SET {r},(HL)|{i:02X}|{j:02X}", ("F", 0xCB), ("F", 0xC6 | r << 3), ("R", i), ("W", j)),
            (f"LD A,(IX{(k ^ 128) - 128:+d})|{m:02X}", ("F", 0xDD), ("F", 0x7E), ("R", k), ("R", m))]
        b.rng.shuffle(some)
        for s in some:
            ins(*s)
    code.append(("F", 0))                            # the decoder prints an instruction when the next one comes
    code += [("-", 255)] * (-len(code) % 4)
    strobes = {"F": (0, 0, 0, 1), "R": (1, 0, 0, 1), "W": (1, 0, 1, 0), "I": (1, 1, 0, 1), "O": (1, 1, 1, 0), "-": (1, 1, 1, 1)}
    v = [x for _, x in code]
    b.record()
    b.go(0, 1, 2)
    b.go(3)
    b.send((0, nibbles(v, 0)), (1, nibbles(v, 4)), (2, [word([s for c, _ in code[k:k + 4] for s in strobes[c]]) for k in range(0, len(code), 4)]),
           (3, [word([c not in "IO" for c, _ in code[k:k + 4]]) for k in range(0, len(code), 4)]))
    b.drained(3)
    b.wait(30)
    wires = dict(**{f"d{i}": UIO + i for i in range(8)}, m1=UO, mreq=UO + 1, rd=UO + 2, wr=UO + 3, iorq=UO + 4)
    lines = [x for w in want for x in w.split("|")]
    b.expect("z80", wires, "z80=instr:rop:wop:warn", 40, lines)


# ---------------------------------------------------------------- SWIM: an STM8 programmer and its target
TICK = 125                                           # a bit is 22 ticks: 2 low and 20 high (1), 20 low and 2 high (0)
SWIM_SEND = """
            {0}
        s{1}: pull block
        k{1}: set l0=0 [1]
            out l0 tsr [7]
            nop [7]
            nop [1]
            set l0=1
            jmp x-- k{1}
            wait fall l0 [7]        ; the acknowledge
            nop [7]
            nop [3]
            ld x 9
            jmp y-- s{1}"""
SWIM_RECEIVE = """
            {0}
        r{1}: clr rx
        q{1}: wait fall l0 [7]
            in l0
            jmp x-- q{1}
            push
            nop [7]
            nop [6]
            set l0=0 [1]
            set l0=1 [7]
            nop [3]
            ld x 9
            jmp y-- r{1}"""


def swim(b):
    b.ties = [(UIO, FAR)]
    b.engine(0, """
            set l0=0 [7]            ; 2 ms after the first low: four pulses at 1 kHz, four at 2 kHz
            ld x 3
            ld y 3
        a:  set l0=1 [3]
            set l0=0 [2]
            jmp x-- a
        c:  set l0=1 [1]
            set l0=0
            jmp y-- c
            set l0=1 [7]
            halt""", tick=125000, out={0: UIO}, od=(0,))
    b.record()
    b.go(0)
    b.wait(12000)
    want, heard, sent = ["enter sequence"], [], []
    line = dict(tick=TICK, od=(0,), bits=10, autopull=False)
    b.engine(1, "set l0=0 [7]\nld x 14\nk: nop [6]\njmp x-- k\nset l0=1\nhalt", out={0: FAR}, **line)
    b.go(1)                                          # the target's synchronization frame: 128 ticks low
    b.wait(60)
    want.append("synchronization frame")

    def byte(v, who=0):
        return who << 9 | v << 1 | parity(v)
    addr = 0x5000 + b.rng.randrange(256)
    old, new = ([b.rng.randrange(256) for _ in range(6)] for _ in range(2))
    for op, n, a, vals in ((2, 6, addr, new), (1, 6, addr, old), (2, 1, 0x7F80, [0xA0]), (0, 0, 0, [])):
        head = [(op << 1 | parity(op)) << 5] + ([byte(v) for v in (n, a >> 16, a >> 8 & 255, a & 255)] if n else [])
        reads = vals if op == 1 else []
        out = head + ([] if reads else [byte(v) for v in vals])
        first = "ld x 4\nld y {}"
        more = "ld y {}"
        b.engine(0, "set l0=1\n" + SWIM_SEND.format(first.format(len(out) - 1), 0)
                 + (SWIM_RECEIVE.format(more.format(len(reads) - 1), 1) if reads else "") + "\nhalt", out={0: UIO}, **line)
        b.engine(1, "set l0=1\n" + SWIM_RECEIVE.format(first.format(len(out) - 1), 0)
                 + (SWIM_SEND.format(more.format(len(reads) - 1), 1) if reads else "") + "\nhalt", out={0: FAR}, **line)
        b.received(0), b.received(1)
        b.go(1)
        b.go(0)
        got = []
        for w in out:
            b.send((0, [w]))
            got += b.received(1)
        if reads:
            for v in reads[:4]:
                b.send((1, [byte(v, 1)]))
            b.drained(0)
            for v in reads[4:]:
                b.send((1, [byte(v, 1)]))
                heard += b.received(0)
        b.drained(0, 1)
        b.wait(80)
        got += b.received(1)
        heard += b.received(0)
        sent += [byte(v, 1) for v in reads]
        assert got == [head[0] >> 5] + out[1:], f"the target heard {got}"
        want += [["system reset"], ["read on-the-fly"], ["write on-the-fly"]][op]
        if n:
            want += [f"byte count 0x{n:02x}", f"address 0x{a:06x}"] + [f"0x{v:02x}" for v in vals]
    assert heard == sent, f"the programmer read {heard}"
    b.expect("swim", dict(swim=UIO), "swim=enterseq:cmd:cmd-unknown:bytes:address:data-write:data-read:nack", 25, want)
