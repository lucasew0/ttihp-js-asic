"""Low-speed USB (1.5 Mbit/s) packets on D+ / D-. USB 2.0 specification, chapters 7 and 8.

Line levels are (dp, dm). Low speed idles in J with D- high.
"""

from dataclasses import dataclass, field

from .line import crc_bits, edges, from_lsb_first, lsb_first, clean

BIT_NS = 1e9 / 1.5e6
J, K, SE0, SE1 = (0, 1), (1, 0), (0, 0), (1, 1)

PIDS = {"OUT": 0x1, "IN": 0x9, "SOF": 0x5, "SETUP": 0xD,
        "DATA0": 0x3, "DATA1": 0xB, "ACK": 0x2, "NAK": 0xA, "STALL": 0xE}
NAMES = {v: k for k, v in PIDS.items()}
TOKENS, DATAS, HANDSHAKES = {"OUT", "IN", "SOF", "SETUP"}, {"DATA0", "DATA1"}, {"ACK", "NAK", "STALL"}

# Limits for a low-speed source (USB 2.0 table 7-10), in ns
EOP_SE0_NS = (1250, 1500)
JITTER_NEXT_NS = 95
JITTER_PAIR_NS = 150
RATE_TOLERANCE = 0.015
# A device answers 2 to 6.5 bit times after the end of the packet (section 7.1.18)
TURNAROUND_BITS = (2.0, 6.5)


class UsbError(Exception):
    pass


def _rev(value, width):
    return int(f"{value:0{width}b}"[::-1], 2)


def crc5(value11):
    """CRC5 of an 11-bit token field, as the 5-bit number that sits above it in the packet."""
    bits = [(value11 >> i) & 1 for i in range(11)]
    return _rev(crc_bits(bits, 5, 0x05, 0x1F) ^ 0x1F, 5)


def crc16(data):
    return _rev(crc_bits(lsb_first(data), 16, 0x8005, 0xFFFF) ^ 0xFFFF, 16)


def pid_byte(name):
    p = PIDS[name]
    return p | ((~p & 0xF) << 4)


def token(name, addr, endp):
    v = addr | (endp << 7)
    v |= crc5(v) << 11
    return bytes([pid_byte(name), v & 0xFF, v >> 8])


def data(name, payload):
    payload = bytes(payload)
    c = crc16(payload)
    return bytes([pid_byte(name)]) + payload + bytes([c & 0xFF, c >> 8])


def handshake(name):
    return bytes([pid_byte(name)])


def stuffed_bits(packet):
    """SYNC and packet bits with a 0 inserted after every six 1s (SYNC's last 1 counts)."""
    out, ones = [], 0
    for b in [0] * 7 + [1] + lsb_first(packet):
        out.append(b)
        ones = ones + 1 if b else 0
        if ones == 6:
            out.append(0)
            ones = 0
    return out


def levels(packet):
    """One line level per bit time, from the first K of SYNC to the J after EOP."""
    line, out = J, []
    for b in stuffed_bits(packet):
        if not b:
            line = K if line == J else J
        out.append(line)
    return out + [SE0, SE0, J]


def waveform(packet, skew_ns=0.0, eop_ns=None, **kw):
    """`skew_ns`: both wires are low for so long whenever they change places; a receiver must stand 210 ns (USB 2.0, TLST).
    `eop_ns`: length of the SE0 at the end; 670 ns must be enough for a receiver (TLEOPR)."""
    out, was = [], J
    for t, v in edges(levels(packet), BIT_NS, **kw):
        if skew_ns and SE0 not in (v, was):
            out.append((t, SE0))
            t += skew_ns
        out.append((t, v))
        was = v
    if eop_ns is not None:
        out[-1] = (out[-2][0] + eop_ns, J)
    return out


@dataclass
class Packet:
    raw: bytes
    start_ns: float
    end_ns: float                 # SE0 to J, the reference point for turnaround
    eop_ns: float
    jitter_ns: float              # worst edge-to-edge error against whole bit times
    errors: list = field(default_factory=list)

    @property
    def name(self):
        return NAMES.get(self.raw[0] & 0xF, "?") if self.raw else "?"

    @property
    def addr(self):
        return self.raw[1] & 0x7F

    @property
    def endp(self):
        return (self.raw[1] >> 7) | ((self.raw[2] & 7) << 1)

    @property
    def payload(self):
        return self.raw[1:-2]


def check_bytes(raw):
    """Errors in a packet's bytes (without SYNC): PID complement, length and CRC."""
    if not raw:
        return ["empty packet"]
    if (raw[0] & 0xF) != (~raw[0] >> 4) & 0xF:
        return [f"bad PID {raw[0]:#04x}"]
    name = NAMES.get(raw[0] & 0xF)
    if name in HANDSHAKES:
        return [] if len(raw) == 1 else [f"{name} with {len(raw)} bytes"]
    if name in TOKENS:
        if len(raw) != 3:
            return [f"{name} with {len(raw)} bytes"]
        v = raw[1] | (raw[2] << 8)
        return [] if v >> 11 == crc5(v & 0x7FF) else ["bad CRC5"]
    if name in DATAS:
        if len(raw) < 3:
            return [f"{name} with {len(raw)} bytes"]
        return [] if raw[-2] | (raw[-1] << 8) == crc16(raw[1:-2]) else ["bad CRC16"]
    return [f"unknown PID {raw[0]:#04x}"]


def destuff(bits):
    """Remove stuffed zeros. Returns (bits, errors)."""
    out, ones, errors = [], 0, []
    for n, b in enumerate(bits):
        if ones == 6:
            if b:
                errors.append(f"seven 1s in a row at bit {n}")
            ones = 0
            continue
        out.append(b)
        ones = ones + 1 if b else 0
    return out, errors


def unpack(bits):
    """NRZI-decoded wire bits, SYNC included, to (packet bytes, errors)."""
    out, errors = destuff(bits)
    if out[:8] != [0] * 7 + [1]:
        errors.append(f"bad SYNC {out[:8]}")
    body = out[8:]
    if len(body) % 8:
        errors.append(f"{len(body)} bits is not a whole number of bytes")
    raw = from_lsb_first(body)
    return raw, errors + check_bytes(raw)


def decode(wave, skew_ns=30, rate_tolerance=0.0):
    """All packets in a recorded (dp, dm) waveform.

    `rate_tolerance` (up to RATE_TOLERANCE) widens the jitter limits for a sender that is off frequency.
    Levels shorter than `skew_ns` are ignored (D+ and D- never switch at the same instant)."""
    wave = clean(wave)
    kept = [(t, v) for i, (t, v) in enumerate(wave)
            if i + 1 == len(wave) or wave[i + 1][0] - t >= skew_ns]
    wave = clean(kept)
    packets, i = [], 0
    while i < len(wave):
        if wave[i][1] != K or (i and wave[i - 1][1] != J):
            i += 1
            continue
        start, bits, worst, errors, prev_err = wave[i][0], [], 0.0, [], None
        while i + 1 < len(wave) and wave[i][1] in (J, K):
            width = wave[i + 1][0] - wave[i][0]
            n = max(1, round(width / BIT_NS))
            err = width - n * BIT_NS
            worst = max(worst, abs(err))
            slack = n * BIT_NS * rate_tolerance
            if abs(err) > JITTER_NEXT_NS + slack:
                errors.append(f"{width:.0f} ns between edges is {err:+.0f} ns off {n} bit times")
            elif prev_err is not None and abs(err + prev_err) > JITTER_PAIR_NS + 2 * slack:
                errors.append(f"paired jitter {err + prev_err:+.0f} ns")
            prev_err = err
            bits += [0] + [1] * (n - 1)
            i += 1
        if i + 1 >= len(wave) or wave[i][1] != SE0 or wave[i + 1][1] != J:
            errors.append(f"no EOP (line went to {wave[i][1]})")
            packets.append(Packet(b"", start, wave[i][0], 0.0, worst, errors))
            i += 1
            continue
        eop = wave[i + 1][0] - wave[i][0]
        if not EOP_SE0_NS[0] <= eop <= EOP_SE0_NS[1]:
            errors.append(f"EOP is {eop:.0f} ns")
        raw, errs = unpack(bits)
        packets.append(Packet(raw, start, wave[i + 1][0], eop, worst, errors + errs))
        i += 1
    return packets
