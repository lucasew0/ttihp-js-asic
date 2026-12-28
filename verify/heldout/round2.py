"""The second dozen of draw.py: qi dsi graycode aud dmx512 st7735 morse miller em4100 seven_segment stepper_motor ir_rc6.
See round1.py for how a test is written."""

from bench import UIO, UO
from round1 import nibbles, parity, word


# ---------------------------------------------------------------- Qi: what a phone tells the charger, 2 kbit/s
def qi(b):
    """Every bit starts with an edge, a 1 has one more in its middle. The coder (NRZI) turns 0 into an edge, so bits go in inverted."""
    b.engine(0, """
            set l0=0
        .wrap_target
            wait txavail
        k:  nop side ~ [1]
            out l0 tsr
            jmp txavail k
            nop side ~              ; the edge that ends the last bit
        .wrap""", tick=125000, out={0: UO}, start={0: 0}, bits=11, lsb=True, tx="nrzi")
    b.record()
    b.go(0)
    want = []

    def send(*body):
        body = list(body)
        x = 0
        for v in body:
            x ^= v
        frame = [0x7FF] + [1 << 10 | (parity(v) ^ 1) << 9 | v << 1 for v in body + [x]]     # start 0, low bit first, odd parity, stop 1
        b.send((0, [v ^ 0x7FF for v in frame]))
        b.drained(0)
        b.wait(22000)
        want.extend(f"{v:02x}" for v in body + [x])
    r = b.rng.randrange
    strength, power, err = r(256), r(256), r(1, 128)
    ident = [r(256) for _ in range(7)]
    send(0x01, strength)
    want.extend([f"Signal Strength: {strength}", "Checksum OK"])
    send(0x71, *ident)
    want.extend(["Identification: Version = {}.{}, Manufacturer = {:02x}{:02x}, Device = {:02x}{:02x}{:02x}{:02x}".format(
        ident[0] >> 4, ident[0] & 15, ident[1], ident[2], ident[3] & 0x7F, *ident[4:]), "Checksum OK"])
    send(0x03, 0x100 - err)
    want.extend([f"Control Error: {-err}", "Checksum OK"])
    send(0x04, power)
    want.extend([f"Received Power: {power}", "Checksum OK"])
    b.expect("qi", dict(qi=UO), "qi=bytes-errors:bytes-data:packets-data:packets-checksum-ok:packets-checksum-err", 5000, want)


# ---------------------------------------------------------------- DSI: light levels, and a dimmer that receives them
def dsi(b):
    te = 1e9 / 1200
    b.engine(0, "\n".join(["set l0=0", ".wrap_target", "wait txavail", *["out l0 tsr"] * 9, "set l0=0 [7]", "nop [3]", ".wrap"]), te,
             out={0: UO}, start={0: 0}, bits=9, tx="manchester", manchester_thomas=True)
    b.engine(1, """
        .wrap_target
            wait rise l0 resync     ; the middle of the start bit
            ld x 7
            nop
        k:  in l0 [2]               ; the middle of a first half
            jmp x-- k
        .wrap""", te / 2, read={0: UO}, rx_bits=8, autopush=True)
    b.record()
    b.go(0, 1)
    b.listen = 1
    b.wait(6000)
    levels = [b.rng.randrange(256) for _ in range(8)]
    b.send((0, levels))
    b.drained(0)
    b.wait(30000)
    b.heard += b.received(1)
    assert b.heard == levels, f"the dimmer heard {b.heard}"
    b.expect("dsi", dict(dsi=UO), "dsi=raw", 20000, [x for v in levels for x in ("Startbit: 0", f"Data: {v:02X}")])


# ---------------------------------------------------------------- Gray code: a rotary encoder with four tracks
def graycode(b):
    b.engine(0, """
        .wrap_target
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr [7]
            nop [7]
            nop [7]
        .wrap""", tick=4000, out={i: UO + i for i in range(4)}, start={i: 0 for i in range(4)})
    b.record()
    b.go(0)
    b.wait(200)
    at, way, pos = 0, 1, []
    for _ in range(63):
        if b.rng.random() < 0.15:
            way = -way
        at += way
        pos.append(at)
    pos.append(pos[-1])
    b.send((0, nibbles([p % 16 ^ p % 16 >> 1 for p in pos], 0)))
    b.drained(0)
    b.wait(600)
    wires = {f"d{i}": UO + i for i in range(4)}
    b.expect("graycode", wires, "graycode=phase", 1000, [str(p % 16) for p in [0] + pos[:-2]])
    b.expect("graycode", wires, "graycode=count", 1000, [str(p) for p in [0] + pos[:-2]])


# ---------------------------------------------------------------- AUD: a trace port that sends only the digits of an address that changed
def aud(b):
    b.engine(0, """
        .wrap_target
            wait fall l0
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
        .wrap""", tick=16.7, out={i: UO + 2 + i for i in range(4)}, read={0: UO})
    b.engine(1, """
        .wrap_target
            wait txavail
            nop side 0 [2]
            out l1 tsr [4]
            nop side 1 [5]
        .wrap""", tick=16.7, out={0: UO, 1: UO + 1}, bits=4)
    b.record()
    b.go(0, 1)
    last, stream, want = 0, [], []
    for _ in range(40):
        keep = b.rng.choice((0, 0, 4, 16, 24, 28))      # how many high bits stay
        new = last >> (32 - keep) << (32 - keep) | b.rng.randrange(1 << (32 - keep)) if keep else b.rng.randrange(1 << 32)
        n = next(k for k in (1, 2, 4, 8) if new >> 4 * k == last >> 4 * k)
        stream += [(1, 8 + (1, 2, 4, 8).index(n))] + [(0, new >> 4 * i & 15) for i in range(n)]
        want.append(f"0x{new:08X}")
        last = new
    stream += [(1, 3)] * (4 - len(stream) % 4)
    b.send((0, nibbles([v for _, v in stream], 0)), (1, [word([s for s, _ in stream[k:k + 4]]) for k in range(0, len(stream), 4)]))
    b.drained(1)
    b.wait(5)
    b.expect("aud", dict(audck=UO, naudsync=UO + 1, **{f"audata{i}": UO + 2 + i for i in range(4)}), "aud", 20, want)


# ---------------------------------------------------------------- DMX512: a start code and 479 lamps at 250 kbit/s, from memory
def dmx512(b):
    b.engine(0, """
            set l0=1
        .wrap_target
            wait txavail
            ld x 6
            set l0=0                ; 114 us of break
        r:  nop [6]
            jmp x-- r
            set l0=1 [7]            ; 16 us of mark
        s:  set l0=0
            ld x 7
        k:  out l0 tsr
            jmp x-- k
            set l0=1 [3]
            jmp txavail s
            nop [7]
        .wrap""", tick=2000, out={0: UO}, bits=8, lsb=True)
    slots = [0] + [b.rng.randrange(256) for _ in range(479)]
    b.pump(slots)
    b.record()
    b.go(0, pump=True)
    b.wait(len(slots) * 46 + 400)
    want = ["Break"]
    for i, v in enumerate(slots):
        want += [f"Channel {i}" if i else "Start code", f"{v} / 0x{v:x}"]
    b.expect("dmx512", dict(dmx=UO), "dmx512=break:startcode:channel:data:error", 100, want)


# ---------------------------------------------------------------- ST7735: commands and pixels for a small display, 10 MHz
def st7735(b):
    b.engine(0, """
            set l0=0 l2=1
        .wrap_target
            wait txavail
            set l2=0 [1]
        w:  out l3 tsr              ; data or command
            ld x 7
        k:  out l1 tsr side 0 [1]
            nop side 1
            jmp x-- k
            nop side 0
            jmp txavail w
            set l2=1 [7]
        .wrap""", tick=25, out={i: UO + i for i in range(4)}, start={0: 0}, bits=9)
    b.record()
    b.go(0)
    msg = [(0, 0x11), (0, 0x2A)] + [(1, v) for v in (0, 2, 0, 0x81)] + [(0, 0x2B)] + [(1, v) for v in (0, 1, 0, 0xA0)] + [(0, 0x2C)]
    msg += [(1, b.rng.randrange(256)) for _ in range(200)] + [(0, 0x29)]
    b.send((0, [dc << 8 | v for dc, v in msg]))
    b.drained(0)
    b.wait(10)
    b.expect("st7735", dict(cs=UO + 2, clk=UO, mosi=UO + 1, dc=UO + 3), "st7735=command:data", 10, [f"{v:02X}" for _, v in msg])


# ---------------------------------------------------------------- Morse code: words of letters and digits
MORSE = dict(zip("abcdefghijklmnopqrstuvwxyz0123456789", """.- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..-
 ...- .-- -..- -.-- --.. ----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.""".split()))


def morse(b):
    """Per dot or dash three bits: is it a dash, does it end the letter, does it end the word."""
    b.engine(0, """
            set l0=0
        .wrap_target
            wait txavail
            set l0=1                ; eight ticks to a unit
            out l1 tsr [5]
            jmp !pin l1 dot
            nop [7]
            nop [7]
        dot: set l0=0
            out l1 tsr [3]
            jmp !pin l1 same
            nop [7]
            nop [7]
        same: out l1 tsr
            jmp !pin l1 on
            nop [7]
            nop [7]
            nop [7]
            nop [7]
        on: nop
        .wrap""", tick=125000, out={0: UO, 1: UO + 1}, start={0: 0}, bits=3)
    b.record()
    b.go(0)
    text = ["".join(b.rng.choice(list(MORSE)) for _ in range(b.rng.randrange(2, 6))) for _ in range(4)]
    words, want = [], []
    for t in text:
        for i, c in enumerate(t):
            for j, m in enumerate(MORSE[c]):
                end = j == len(MORSE[c]) - 1
                words.append((m == "-") << 2 | end << 1 | (end and i == len(t) - 1))
        want += list(t) + [t]
    b.send((0, words))
    b.drained(0)
    b.wait(30000)
    b.expect("morse:timeunit=0.001", dict(data=UO), "morse=letter:word", 10000, want)


# ---------------------------------------------------------------- Modified Miller code: a reader talks to an ISO 14443 A card, 106 kbit/s
def miller(b):
    """A 1 is a pause in the middle of the bit, a 0 one at its start, but none after a 1. The program keeps the last bit in its place."""
    b.engine(0, """
            set l0=1
        .wrap_target
            wait txavail            ; sixteen ticks to a bit
        z:  set l0=0 [3]            ; a 0 after a 0; also the start
            set l0=1 [7]
        f:  jmp !txavail endz
            out l1 tsr [1]
            jmp !pin l1 z
        one: nop [7]
            set l0=0 [3]
            set l0=1
            jmp !txavail end
            out l1 tsr
            jmp pin l1 one
            nop [7]                 ; a 0 after a 1
            nop [2]
            jmp f
        endz: nop [2]               ; the end is one more 0
            set l0=0 [3]
            set l0=1
        end: ld x 20
        p:  nop [7]
            jmp x-- p
        .wrap""", tick=1e9 / 106000 / 16, out={0: UO, 1: UO + 1}, bits=9, lsb=True)
    b.record()
    b.go(0)
    want = []
    for n in (2, 9, 4):
        data = [b.rng.randrange(256) for _ in range(n)]
        w = [v | (parity(v) ^ 1) << 8 for v in data]
        b.pump(w)                                   # from memory: an empty queue ends the frame, so a host that pauses must not feed it
        b.go(pump=True)
        b.wait(n * 86 + 400)
        s = "0" + "".join(str(v >> i & 1) for v in w for i in range(9)) + "0"
        want.append("".join(x + " " * (i % 4 == 3) for i, x in enumerate(s)))
    b.expect("miller", dict(data=UO), "miller=bitstring", 100, want)


# ---------------------------------------------------------------- EM4100: an RFID tag that repeats its number
def em4100(b):
    b.engine(0, """
            set l0=0
        .wrap_target
            out l0 tsr
        .wrap""", tick=256000, out={0: UO}, start={0: 0}, tx="manchester", manchester_thomas=True)
    b.record()
    b.go(0)
    b.wait(2000)
    want, words = [], []
    for _ in range(3):
        rows = [b.rng.randrange(16) for _ in range(10)]
        col = 0
        for v in rows:
            col ^= v
        v = 0x1FF
        for x in rows:
            v = v << 5 | x << 1 | parity(x)
        v = v << 5 | col << 1
        words += [v >> s & 0xFFFF for s in (48, 32, 16, 0)] * 2
        want += ["Tag: " + "".join(f"{x:X}" for x in rows)] * 2
    b.send((0, [0] + words + [0]))                   # a reader never sees the start of the first round or the end of the last
    b.drained(0)
    b.wait(12000)
    b.expect("em4100", dict(data=UO), "em4100=tag:rowparity-err:colparity-err", 5000, want)


# ---------------------------------------------------------------- Seven-segment display: eight lines from two engines
SEGMENTS = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F, 0x77, 0x7C, 0x39, 0x5E, 0x79, 0x71]


def seven_segment(b):
    for e in (0, 1):
        b.engine(e, """
        .wrap_target
            wait rise l0
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
        .wrap""", tick=16.7, out={i: UIO + 4 * e + i for i in range(4)}, read={0: UO}, start={i: 0 for i in range(4)})
    b.engine(2, """                 ; one digit every 2 ms
            set l0=0
        .wrap_target
            pull block
            ld y 3
        k:  set l0=1 [3]
            set l0=0 [2]
            jmp y-- k
        .wrap""", tick=250000, out={0: UO}, start={0: 0}, autopull=False)
    b.record()
    b.go(0, 1, 2)
    digits, last = [], None
    for _ in range(31):
        last = b.rng.choice([(d, p) for d in range(16) for p in (0, 1) if (d, p) != last])
        digits.append(last)
    lines = [SEGMENTS[d] | p << 7 for d, p in digits] + [0]
    b.send((0, nibbles(lines, 0)), (1, nibbles(lines, 4)), (2, [0] * 8))
    b.drained(2)
    b.wait(11000)
    b.expect("seven_segment", dict(zip("abcdefg", range(UIO, UIO + 7)), dp=UIO + 7), "seven_segment", 20000,
             [" "] + [f"{d:X}" + "." * p for d, p in digits])


# ---------------------------------------------------------------- Stepper motor: step and direction, every step with its own delay
def stepper_motor(b):
    b.engine(0, """
            set l0=0
        .wrap_target
            wait txavail
            out l1 tsr              ; direction
            clr rx
            ld y 7
        k:  out l2 tsr [1]          ; eight bits of delay go round over a spare pin into X
            in l2
            jmp y-- k
            ld x rx
            set l0=1 [3]
            set l0=0
        d:  nop [6]
            jmp x-- d
        .wrap""", tick=1000, out={0: UO, 1: UO + 1, 2: UO + 2}, start={0: 0}, bits=9)
    b.record()
    b.go(0)
    moves, want_pos, want_speed, pos = [], [], [], 0
    for _ in range(3):
        way, n = b.rng.randrange(2), b.rng.randrange(20, 40)
        ramp = [max(10, 200 - 12 * min(i, n - 1 - i)) for i in range(n)]
        moves += [(way, v) for v in ramp]
    moves.append((0, 255))
    for way, v in moves[:-1]:                           # a step's delay lies between it and the next one
        want_speed.append(1e6 / (41 + 8 * (v + 1)))
        pos += 1 if way else -1
        want_pos.append(f"{pos} steps")
    b.send((0, [w << 8 | v for w, v in moves]))
    b.drained(0)
    b.wait(3000)
    wires = dict(step=UO, dir=UO + 1)
    b.expect("stepper_motor", wires, "stepper_motor=position", 500, want_pos)
    got = [float(s.split()[0]) for s in b.sigrok("stepper_motor", wires, "stepper_motor=speed", 500)]
    near = [abs(x - y) <= 0.01 * y + 1 for x, y in zip(got, want_speed)]
    b.results.append(([len(got), near.count(False)], [len(want_speed), 0]))


# ---------------------------------------------------------------- RC-6: an infrared remote, mode 0, without the carrier
def ir_rc6(b):
    b.engine(0, "\n".join(["set l0=0", ".wrap_target", "wait txavail", "set l0=1 [5]", "set l0=0 [1]", *["out l0 tsr"] * 4,
                           "out l0 tsr [1]          ; the toggle bit is twice as long", *["out l0 tsr"] * 16, "set l0=0 [7]", "nop [7]", ".wrap"]),
             tick=444500, out={0: UO}, start={0: 0}, bits=7, tx="manchester", manchester_thomas=True)
    b.record()
    b.go(0)
    want = []
    for i in range(4):
        addr, cmd = b.rng.randrange(256), b.rng.randrange(256)
        v = 1 << 20 | (i & 1) << 16 | addr << 8 | cmd
        b.send((0, [v >> 14, v >> 7 & 127, v & 127]))
        b.drained(0)
        b.wait(40000)
        # The decoder says the header again at an edge that completes no bit: when the address starts with the toggle bit's level
        want += ["Synchronisation", "Startbit", "Field: 0", f"Toggle: {i & 1}"] * (1 + (addr >> 7 == i & 1)) + [f"Address: {addr:02X}", f"Data: {cmd:02X}"]
    b.expect("ir_rc6:polarity=active-high", dict(ir=UO), "ir_rc6=sync:startbit:field:togglebit:address:command", 10000, want)
