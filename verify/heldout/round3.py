"""The third dozen of draw.py: dcf77 microwire parallel em4305 usb_power_delivery signature sdcard_sd avr_pdi rc_encode ir_nec
mdio maple_bus. See round1.py for how a test is written."""

import calendar
import zlib

from bench import UIO, UO
from round1 import bits, nibbles, parity, word


def packed(bs, n=16):
    """A list of bits as words of n, the first bit sent first."""
    assert len(bs) % n == 0
    return [word(bs[k:k + n]) for k in range(0, len(bs), n)]


def low_first(value, n):
    return [value >> i & 1 for i in range(n)]


# ---------------------------------------------------------------- DCF77: the German time signal, one bit a second
def dcf77(b):
    """Per second two bits: does a pulse start (not in the last second of a minute), is it a long one. The program is the one for real
    time with a divider of 60000; here it runs a thousand times faster, and sigrok is told that a clock lasts a thousand times longer."""
    fast = 1000
    b.engine(0, """
            set l0=0
        .wrap_target
            out l0 tsr              ; a tick is a millisecond
            ld x 97
        s:  jmp x-- s
            out l0 tsr              ; 100 ms later: high for a 1
            ld x 97
        l:  jmp x-- l
            set l0=0 [2]
            ld y 3
        q:  ld x 196                ; the other 800 ms
        r:  jmp x-- r
            jmp y-- q
        .wrap""", tick=1e6 / fast, out={0: UO}, start={0: 0})
    b.record()
    seconds, want = [(1, b.rng.randrange(2)) for _ in range(b.rng.randrange(3, 9))] + [(0, 0)], []

    def bcd(v, n):
        return low_first(v // 10 << 4 | v % 10, n)
    for _ in range(2):
        weather, call, leap, summer = b.rng.randrange(1 << 14), *(b.rng.randrange(2) for _ in range(3))
        change = b.rng.randrange(2)
        y, mo, h, mi = b.rng.randrange(100), b.rng.randrange(1, 13), b.rng.randrange(24), b.rng.randrange(60)
        d = b.rng.randrange(1, calendar.monthrange(2000 + y, mo)[1] + 1)
        day = calendar.weekday(2000 + y, mo, d) + 1
        date = bcd(d, 6) + low_first(day, 3) + bcd(mo, 5) + bcd(y, 8)
        m, hr = bcd(mi, 7), bcd(h, 6)
        minute = [0] + low_first(weather, 14) + [call, change, summer, 1 - summer, leap, 1] + m + [sum(m) & 1] + hr + [sum(hr) & 1]
        minute += date + [sum(date) & 1]
        seconds += [(1, v) for v in minute] + [(0, 0)]
        no = lambda v: "" if v else "not "
        want += ["Start of minute (always 0)", f"Special bits: {weather:014b}", f"Call bit: {no(call)}set",
                 f"Summer time announcement: {no(change)}active", f"CEST: {no(summer)}in effect", f"CET: {no(1 - summer)}in effect",
                 f"Leap second announcement: {no(leap)}active", "Start of encoded time (always 1)", f"Minutes: {mi}", "Minute parity: OK",
                 f"Hours: {h}", "Hour parity: OK", f"Day: {d}", f"Day of week: {day} ({calendar.day_name[day - 1]})",
                 f"Month: {mo} ({calendar.month_name[mo]})", f"Year: {y}", "Date parity: OK"]
    seconds += [(0, 0)] * (-len(seconds) % 8)
    words = packed([v for s in seconds for v in s])
    b.send((0, words[:4]))
    b.go(0)
    b.send((0, words[4:]))
    b.drained(0)
    b.wait(9000)
    b.expect("dcf77", dict(data=UO), "dcf77=start-of-minute:special-bits:call-bit:summer-time:cest:cet:leap-second:start-of-time:minute:"
             "minute-parity:hour:hour-parity:day:day-of-week:month:year:date-parity:warnings", 1000000, want, stretch=fast)


# ---------------------------------------------------------------- Microwire: a serial EEPROM of the 93C46 kind, and its answers
def microwire(b):
    b.engine(0, """
            set l0=0 l1=0 l3=0
        .wrap_target
            wait txavail
            set l3=1 [2]
            ld x 24
        k:  out l1 tsr side 0 [3]
            nop side 1 [2]
            in l2                   ; what the memory put out after the rise
            jmp x-- k
            nop side 0 [3]
            set l1=0 l3=0 [7]
        .wrap""", tick=500, out={0: UO, 1: UO + 1, 3: UO + 3}, read={2: UO + 2}, start={0: 0, 1: 0, 3: 0}, bits=5, rx_bits=5, autopush=True)
    b.engine(1, """
            set l0=0
        .wrap_target
            wait rise l1
            out l0 tsr
        .wrap""", tick=16.7, out={0: UO + 2}, read={1: UO}, start={0: 0}, bits=5)
    b.record()
    b.go(0, 1)
    b.listen = 0
    want, there, back = [], [], []
    for _ in range(6):
        read, addr, v = b.rng.randrange(2), b.rng.randrange(64), b.rng.randrange(1 << 16)
        si = [1] + ([1, 0] if read else [0, 1]) + bits(addr, 6) + ([0] * 16 if read else bits(v, 16))
        so = [0] * 9 + (bits(v, 16) if read else [0] * 16)
        there, back = there + si, back + so
        want += ["Start bit"] + [x for i, o in zip(si[1:], so[1:]) for x in (f"SI bit: {i}", f"SO bit: {o}")]
    b.send((1, packed(back, 5)), (0, packed(there, 5)))
    b.drained(0)
    b.idle(120)
    assert b.heard == packed(back, 5), f"the chip did not hear the memory: {b.heard} for {packed(back, 5)}"
    b.expect("microwire", dict(cs=UO + 3, sk=UO, si=UO + 1, so=UO + 2), "microwire=start-bit:si-bit:so-bit:warning", 50, want)


# ---------------------------------------------------------------- Parallel bus: eight data lines and a clock, two bytes to a word
def parallel(b):
    for e in (0, 1):
        b.engine(e, """
        .wrap_target
            wait fall l0
            out l0 tsr
            out l1 tsr
            out l2 tsr
            out l3 tsr
        .wrap""", tick=16.7, out={i: UIO + 4 * e + i for i in range(4)}, read={0: UO})
    b.engine(2, """
        .wrap_target
            pull block
            ld y 3
        k:  set l0=0 [7]
            set l0=1 [6]            ; everything is stable at the rise
            jmp y-- k
        .wrap""", tick=25, out={0: UO}, autopull=False)
    b.record()
    b.go(0, 1, 2)
    data = [b.rng.randrange(256) for _ in range(200)]
    b.send((0, nibbles(data, 0)), (1, nibbles(data, 4)), (2, [0] * 50))
    b.drained(2)
    b.wait(10)
    wires = dict(clk=UO, **{f"d{i}": UIO + i for i in range(8)})
    b.expect("parallel", wires, "parallel=items", 10, [f"{v:02x}" for v in data[:-1]])
    b.expect("parallel:wordsize=2:endianness=big", wires, "parallel=words", 10, [f"{x:02x}{y:02x}" for x, y in zip(data[:-2:2], data[1:-2:2])])


# ---------------------------------------------------------------- EM4305: a reader writes an RFID tag by switching its 125 kHz field
def em4305(b):
    b.engine(0, """
            set l0=0
        .wrap_target
        i:  nop side 1 [3]          ; the field while there is nothing to say; a tick is 1 us, a cycle 8
            nop side 0 [2]
            jmp !txavail i
            ld y 54                 ; first field stop, 55 cycles
        s:  nop [6]
            jmp y-- s
        b:  ld x 15
        c:  nop side 1 [3]          ; every bit starts with 16 cycles
            nop side 0 [2]
            jmp x-- c
            out l1 tsr
            ld x 15
            jmp pin l1 one
        z:  nop [6]                 ; a 0 goes on with 16 cycles of nothing, a 1 with 16 more
            jmp x-- z
            jmp n
        one: nop side 1 [3]
            nop side 0 [2]
            jmp x-- one
        n:  jmp txavail b
        .wrap""", tick=1000, out={0: UO, 1: UO + 1}, start={0: 0}, bits=3)
    b.record()
    b.go(0)
    b.wait(3500)
    want = []
    for _ in range(5):
        cmd, name = b.rng.choice([(2, "Write word"), (6, "Protect")])
        addr = b.rng.choice([0, 1, 2, 2, 3, 7, 8, 9, 10, 11, 12, 13])
        frame = [1] * 9
        while "1" * 9 in "".join(map(str, frame)):              # more than 300 cycles of field, which sigrok takes for the end
            data = [b.rng.randrange(256) for _ in range(4)]
            frame = [0] + bits(cmd, 3) + [parity(cmd)] + low_first(addr, 4) + [0, 0, parity(addr)]
            for v in data:
                frame += bits(v, 8) + [parity(v)]
            frame += bits(data[0] ^ data[1] ^ data[2] ^ data[3], 8) + [0]
        b.send((0, packed(frame, 3)))
        b.drained(0)
        b.wait(5000)
        want += [name, "Row parity OK", f"Addr: {addr}", "Zero bits", "Row parity OK"]
        want += [x for v in data for x in (f"Data: {v:X}", "Row parity OK")] + ["Column parity OK", "Stop bit"]
        if addr == 2:
            want.append(f"Write password: {word([x for v in data[::-1] for x in bits(v, 8)]):X}")
    b.send((0, packed([0] * 57, 3)))                    # the reader's next word, whose field stop ends the last one
    b.drained(0)
    b.expect("em4305", dict(data=UO), "em4305=opcode:address:bitrate", 500, want)


# ---------------------------------------------------------------- USB Power Delivery: a charger and a phone agree on a voltage, 300 kbit/s
CODE_4B5B = [0b11110, 0b01001, 0b10100, 0b10101, 0b01010, 0b01011, 0b01110, 0b01111, 0b10010, 0b10011, 0b10110, 0b10111, 0b11010, 0b11011,
             0b11100, 0b11101]
SYNC1, SYNC2, EOP = 0b11000, 0b10001, 0b01101


def usb_power_delivery(b):
    """Biphase mark: an edge starts every bit, a 1 has one more in its middle. The program makes the preamble itself."""
    b.engine(0, """
            set l0=0
        .wrap_target
            wait txavail
            ld x 31                 ; 0 and 1, 32 times; eight ticks to a bit
        p:  nop side ~ [7]
            nop side ~ [3]
            nop side ~ [2]
            jmp x-- p
        k:  nop side ~ [3]
            out l0 tsr [2]
            jmp txavail k
            nop side ~              ; the edge that ends the last bit
        .wrap""", tick=1e9 / 300000 / 8, out={0: UO}, start={0: 0}, bits=5, lsb=True, tx="nrzi")
    b.record()
    b.go(0)
    want = []

    def send(kind, name, source, *objects):
        ident, rev = b.rng.randrange(8), b.rng.randrange(3)
        head = len(objects) << 12 | ident << 9 | source << 8 | rev << 6 | source << 5 | kind
        body = head.to_bytes(2, "little") + b"".join(v.to_bytes(4, "little") for v in objects)
        crc = zlib.crc32(body)
        sym = [SYNC1] * 3 + [SYNC2] + [CODE_4B5B[n] for v in body + crc.to_bytes(4, "little") for n in (v & 15, v >> 4)] + [EOP]
        b.pump([v ^ 31 for v in sym])                   # from memory: an empty queue ends the packet; the coder turns a 0 into an edge
        b.go(pump=True)
        b.wait(len(sym) * 17 + 1600)
        want.extend(["SOP", f"H:{head:04x}", f"(r{rev + 1}) {('SNK', 'SRC')[source]}[{ident}]: {name}"])
        for i, v in enumerate(objects):
            want.append(f"[{i}]{v:08x}")
        want.extend([f"CRC:{crc:08x}", "EOP"])
    r = b.rng.randrange
    send(1, "SOURCE CAP", 1, *[r(1 << 10) << 10 | r(1 << 10) for _ in range(r(1, 6))])
    send(1, "GOOD CRC", 0)
    send(2, "REQUEST", 0, 1 << 28 | r(1 << 20))
    send(3, "ACCEPT", 1)
    send(6, "PS RDY", 1)
    send(15, "VDM", 1, 0xFF008001, r(1 << 32))
    b.expect("usb_power_delivery", dict(cc1=UO), "usb_power_delivery=sop:header:src:snk:data:crc:eop:warnings", 50, want)


# ---------------------------------------------------------------- Signature analysis: the four digits that an HP 5004A shows for a test point
def signature(b):
    b.engine(0, """
            set l0=0 l2=0 l3=0
        .wrap_target
            wait txavail
            set l2=1                ; START
            ld x 255
        k:  out l1 tsr side 1 [1]
            nop side 0 [1]          ; read at the fall
            jmp x-- k
            set l3=1                ; STOP
            nop side 1 [1]
            nop side 0 [1]
            set l2=0 l3=0
            nop side 1 [1]
            nop side 0 [1]
        .wrap""", tick=50, out={i: UO + i for i in range(4)}, start={0: 0, 2: 0, 3: 0})
    b.record()
    b.go(0)
    want = []
    for _ in range(6):
        points = [b.rng.randrange(2) for _ in range(256)]
        reg = 0
        for d in points:                                # x^16 + x^12 + x^9 + x^7 + 1, as in the instrument's manual
            reg = reg << 1 & 0xFFFF | (d ^ reg >> 6 ^ reg >> 8 ^ reg >> 11 ^ reg >> 15) & 1
        b.send((0, packed(points)))
        want.append("".join("0123456789ACFHPU"[reg >> s & 15] for s in (12, 8, 4, 0)))
    b.drained(0)
    b.wait(10)
    b.expect("signature", dict(start=UO + 2, stop=UO + 3, clk=UO, data=UO + 1), "signature=sig", 25, want)


# ---------------------------------------------------------------- SD card: a host starts a card up, and the card answers on the same wire
def crc7(bs):
    c = 0
    for v in bs:
        c = c << 1 & 0x7F ^ (0x09 if (c >> 6 ^ v) & 1 else 0)
    return c


def sdcard_sd(b):
    """The command line is open drain here, as it is while cards are being found. 400 kHz."""
    cmd, card = UIO, UIO + 1
    b.ties = [(cmd, card)]
    b.engine(0, """
            set l0=0 l1=1
        .wrap_target
            wait txavail
            ld x 47
        k:  out l1 tsr side 0 [1]
            nop side 1
            jmp x-- k
            set l1=1 side 0 [1]     ; the card's turn
            ld y 63
        r:  nop side 0 [1]
            in l1 side 1
            jmp y-- r
            nop side 0
        .wrap""", tick=625, out={0: UO, 1: cmd}, od=(1,), start={0: 0}, autopush=True)
    b.engine(1, """
        .wrap_target
            wait low l1             ; the start bit
            ld x 52                 ; 48 bits and five clocks of rest
        c:  wait rise l0
            jmp x-- c
            ld y 47
        r:  wait fall l0
            out l1 tsr
            jmp y-- r
            wait fall l0
            set l1=1
        .wrap""", tick=16.7, out={1: card}, read={0: UO}, od=(1,))
    b.record()
    b.go(0, 1)
    b.listen = 0
    r = b.rng.randrange
    rca, block, check = r(1 << 16), r(1, 2048), r(256)
    status = lambda: r(1 << 32)
    plan = [(8, "SEND_IF_COND", 0x100 | check, "cmd", "Send interface condition to card", "R7", 0x100 | check),
            (55, "APP_CMD", 0, "cmd", "Next command is an application-specific command", "R1", status()),
            (41, "SD_SEND_OP_COND", 0x40FF8000, "acmd", "Send HCS info and activate the card init process", "R3", 0xC0FF8000),
            (3, "SEND_RELATIVE_ADDR", 0, "cmd", "Ask card for new relative card address (RCA)", "R6", rca << 16 | r(1 << 16)),
            (7, "SELECT/DESELECT_CARD", rca << 16, "cmd", "Select / deselect card", "R6", status()),
            (16, "SET_BLOCKLEN", block, "cmd", "CMD16", "R1", status()),
            (13, "SEND_STATUS", rca << 16, "cmd", "Send card status register", "R1", status()),
            (17, "READ_SINGLE_BLOCK", r(1 << 32), "cmd", "CMD17", "R1", status())]
    want, answers = [], []
    for n, name, arg, kind, what, reply, back in plan:
        there = [0, 1] + bits(n, 6) + bits(arg, 32)
        crc = crc7(there)
        answer = [0, 0] + bits(63 if reply == "R3" else n, 6) + bits(back, 32)
        crc_back = 127 if reply == "R3" else crc7(answer)
        answer += bits(crc_back, 7) + [1]
        b.send((1, packed(answer)), (0, packed(there + bits(crc, 7) + [1])))
        b.drained(0)
        b.idle(400)
        answers.append(answer)
        label = f"{'A' * (kind == 'acmd')}CMD{n}"
        full = f"{name} ({n})"
        want += ["Transmission: host", f"Command: {full}", f"Argument: 0x{arg:08x}", f"CRC: 0x{crc:x}", f"{label} ({name}): {what}"]
        if reply == "R3":
            want += ["Reply: R3", "Transmission: card", "Reserved", "Argument", "Reserved"]
        else:
            if n == 55:                 # the decoder already looks it up among the application commands
                full = "Non-existant (55)"
            want += ["Transmission: card", f"Command: {full}", f"Argument: 0x{back:08x}", f"CRC: 0x{crc_back:x}", f"Reply: {reply}"]
    for k, answer in enumerate(answers):
        got = "".join(f"{w:016b}" for w in b.heard[4 * k:4 * k + 4])
        assert "".join(map(str, answer)) in got, f"the host heard {got}"
    show = ":".join(f"{kind}{n}" for n, _, _, kind, *_ in plan)
    b.expect("sdcard_sd", dict(cmd=cmd, clk=UO), f"sdcard_sd={show}:field-transmission:field-cmd:field-arg:field-crc", 200, want)


# ---------------------------------------------------------------- AVR PDI: a programmer talks to an ATxmega, whose answers use the same wire
def avr_pdi(b):
    data, device = UIO, UIO + 1
    b.ties = [(data, device)]
    b.engine(0, """
            set l0=1 l1=1
        .wrap_target
        i:  set l1=1 side 0 [1]     ; the clock never rests
            nop side 1
            jmp !txavail i
            ld x 11
        k:  out l1 tsr side 0 [1]
            nop side 1
            jmp x-- k
        .wrap""", tick=250, out={0: UO, 1: data}, od=(1,), bits=12)
    b.engine(1, """
        .wrap_target
            wait txavail
            wait fall l0
            out l1 tsr
        .wrap""", tick=16.7, out={1: device}, read={0: UO}, od=(1,), bits=12)
    b.record()
    b.go(0, 1)
    b.wait(20)
    want = []
    frame = lambda v: word([0] + low_first(v, 8) + [parity(v), 1, 1])
    number = lambda n: [b.rng.randrange(256) for _ in range(n)]
    hexa = lambda vs: "0x" + "".join(f"{v:02x}" for v in vs[::-1])

    def order(opcode, insn, text, *sent, answer=None):
        b.send((0, [frame(v) for v in [opcode] + [v for part in sent for v in part]]))
        b.drained(0)
        b.wait(25)
        parts = list(sent)
        if answer:
            b.send((1, [frame(v) for v in answer]))
            b.drained(1)
            b.wait(25)
            parts.append(answer)
        want.extend([f"Insn: {insn}"] + [f"Data: {hexa(p)}" for p in parts] + [" ".join([text] + [hexa(p) for p in parts])])
    order(0xC1, "STCS reset, i1", "STCS reset", [0x59])
    order(0xC2, "STCS ctrl, i1", "STCS ctrl", number(1))
    order(0xE0, "KEY i8", "KEY", [0xFF, 0x88, 0xD8, 0xCD, 0x45, 0xAB, 0x89, 0x12])
    order(0x80, "LDCS status, m1", "LDCS status", answer=number(1))
    order(0x4C, "STS a4, i1", "STS", number(4), number(1))
    order(0x0D, "LDS a4, m2", "LDS", number(4), answer=number(2))
    n = b.rng.randrange(1, 9)
    order(0xA0, "REPEAT i1", "REPEAT", [n])
    order(0x64, "ST *(ptr++) i1", "ST *(ptr++)", *[number(1) for _ in range(n + 1)])
    b.expect("avr_pdi", dict(reset=UO, data=data), "avr_pdi=opcode:data-prog:data-dev:cmd-data:parity-err:stop-err:break", 100, want)


# ---------------------------------------------------------------- PT2262: the encoder in cheap radio remotes, with three kinds of digit
def rc_encode(b):
    b.engine(0, """
            set l0=0
        .wrap_target
            wait txavail
            ld x 23
        k:  set l0=1 [3]            ; four ticks to a pulse of 350 us: short-long or long-short, twice per digit
            out l0 tsr [7]
            set l0=0 [2]
            jmp x-- k
            set l0=1 [3]            ; sync: short, then 31 times that
            set l0=0 [3]
            ld x 14
        s:  nop [6]
            jmp x-- s
        .wrap""", tick=87500, out={0: UO}, start={0: 0}, bits=12)
    b.record()
    b.go(0)
    want = []
    for _ in range(3):
        digits = [b.rng.choice("01f") for _ in range(12)]
        b.send((0, packed([v for d in digits for v in {"0": (0, 0), "1": (1, 1), "f": (0, 1)}[d]], 12)))
        want += digits + ["Sync"]
    b.drained(0)
    b.wait(50000)
    b.expect("rc_encode", dict(data=UO), "rc_encode=bit-0:bit-1:bit-f:bit-U:bit-sync", 5000, want)


# ---------------------------------------------------------------- NEC infrared remote, without the carrier
def ir_nec(b):
    b.engine(0, """
            set l0=0
        .wrap_target
            wait txavail
            ld x 15                 ; eight ticks to a unit of 562.5 us
            set l0=1
        a:  nop [6]                 ; 16 units on
            jmp x-- a
            set l0=0 [7]            ; 8 units off
            ld x 6
        g:  nop [6]
            jmp x-- g
            ld x 31
        k:  set l0=1 [7]
            set l0=0 [4]
            out l1 tsr
            jmp !pin l1 n           ; a 1 is two units longer
            nop [7]
            nop [7]
        n:  jmp x-- k
            set l0=1 [7]            ; stop bit
            set l0=0
            ld y 71                 ; 40 ms of rest, also when the next message already waits
        z:  nop [6]
            jmp y-- z
        .wrap""", tick=562500 / 8, out={0: UO, 1: UO + 1}, start={0: 0}, lsb=True)
    b.record()
    b.go(0)
    want = []
    for _ in range(3):
        a, c = b.rng.randrange(256), b.rng.randrange(256)
        b.send((0, [a | (a ^ 255) << 8, c | (c ^ 255) << 8]))
        want += ["Leader code", f"Address: 0x{a:02X}", f"Address#: 0x{a ^ 255:02X}", f"Command: 0x{c:02X}", f"Command#: 0x{c ^ 255:02X}"]
    b.drained(0, limit_us=1e6)
    b.wait(120000)
    b.expect("ir_nec:polarity=active-high", dict(ir=UO), "ir_nec=leader-code:repeat-code:addr:addr-inv:cmd:cmd-inv:warnings", 10000, want)


# ---------------------------------------------------------------- MDIO: a network controller reads and writes a PHY's registers, 2.5 MHz
def mdio(b):
    mac, phy = UIO, UIO + 1
    b.ties = [(mac, phy)]
    b.engine(0, """
            set l0=0
        .wrap_target
            wait txavail
            ld x 63
        k:  out l1 tsr side 0 [3]
            in l1 side 1 [2]
            jmp x-- k
            nop side 0 [3]
        .wrap""", tick=50, out={0: UO, 1: mac}, od=(1,), start={0: 0}, autopush=True)
    b.engine(1, """
        .wrap_target
            ld x 46                 ; to the first turnaround bit
        c:  wait rise l0
            jmp x-- c
            wait fall l0
            set l1=0
            ld y 15
        r:  wait fall l0
            out l1 tsr
            jmp y-- r
            wait fall l0
            set l1=1
        .wrap""", tick=16.7, out={1: phy}, read={0: UO}, od=(1,))
    b.record()
    b.go(0, 1)
    b.listen = 0
    want, last = [], []
    for _ in range(8):
        read, port, reg, v = b.rng.randrange(2), b.rng.randrange(32), b.rng.randrange(32), b.rng.randrange(1 << 16)
        there = [1] * 32 + [0, 1] + ([1, 0] if read else [0, 1]) + bits(port, 5) + bits(reg, 5) + ([1, 1] if read else [1, 0])
        b.send((1, [v if read else 0xFFFF]), (0, packed(there + ([1] * 16 if read else bits(v, 16)))))
        b.drained(0)
        b.idle(30)
        last.append(v)
        op = "READ" if read else "WRITE"
        want += ["PRE #32", "ST (Clause 22)", f"OP: {op}", f"PHYAD: {port:02d}", f"REGAD: {reg:02d}", "TA", f"DATA: {v:04X}",
                 f"{op}:{' ' * (1 + read)}{v:04X} PHYAD: {port:02d} REGAD: {reg:02d}"]
    assert b.heard[3::4] == last, "the chip did not hear the PHY"
    b.expect("mdio", dict(mdc=UO, mdio=mac), "mdio=frame:frame-idle:frame-error:decode", 25, want)


# ---------------------------------------------------------------- Maple bus: a Dreamcast and its controller, two lines that take turns as the clock
def maple_bus(b):
    b.engine(0, """
            set l0=1 l1=1
        .wrap_target
            wait txavail
            set l0=0 [1]            ; start: B falls four times while A is low
            ld x 3
        s:  set l1=0 [1]
            set l1=1
            jmp x-- s
            set l0=1 [1]
        w:  ld x 3
        k:  out l1 tsr
            set l0=0                ; A falls: read B
            set l1=1
            out l0 tsr
            set l1=0                ; B falls: read A
            set l0=1
            jmp x-- k
            jmp txavail w
            set l1=0 [1]            ; end: A falls twice while B is low
            set l0=0 [1]
            set l0=1 [1]
            set l0=0 [1]
            set l0=1 [1]
            set l1=1 [7]
        .wrap""", tick=1000 / 7, out={0: UO, 1: UO + 1}, bits=8)
    b.record()
    b.go(0)
    want = []
    for _ in range(5):
        n = b.rng.randrange(0, 12)
        body = [n] + [b.rng.randrange(256) for _ in range(3 + 4 * n)]
        x = 0
        for v in body:
            x ^= v
        b.pump(body + [x])                              # from memory: an empty queue ends the frame
        b.go(pump=True)
        b.wait(len(body) * 5 + 40)
        names = ["Size", "SrcAP", "DstAP", "Cmd"] + ["Data"] * 4 * n + ["Cksum"]
        want += ["Start pattern"] + [f"{k}: {v:02X}" for k, v in zip(names, body + [x])] + ["End pattern"]
    b.expect("maple_bus", dict(sdcka=UO, sdckb=UO + 1), "maple_bus=start:end:start-with-crc:occupancy:reset:size:source:dest:command:data:"
             "checksum:frame-error:checksum-error:size-error", 50, want)
