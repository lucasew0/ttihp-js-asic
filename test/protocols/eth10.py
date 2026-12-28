"""10 Mbit/s Ethernet (10BASE-T) frames with Manchester coding. IEEE 802.3 clauses 3, 7 and 14.

The line is one level: the sign of the differential pair, 0 when idle. A data 1 is low then high.
"""

from dataclasses import dataclass, field

from .line import clean, crc_bits, edges, from_lsb_first, lsb_first

BIT_NS = 100.0
HALF_NS = 50.0
PREAMBLE = b"\x55" * 7 + b"\xD5"
MIN_FRAME, MAX_FRAME = 64, 1518
TP_IDL_NS = 250                    # minimum high level after the last bit
TX_JITTER_NS = 11                  # clause 14.3.1.2.3, zero crossings at the transmitter
IFG_NS = 9600


def fcs(frame):
    """Frame check sequence bytes in the order they are sent."""
    reg = crc_bits(lsb_first(frame), 32, 0x04C11DB7, 0xFFFFFFFF) ^ 0xFFFFFFFF
    return bytes(int(f"{(reg >> s) & 0xFF:08b}"[::-1], 2) for s in (24, 16, 8, 0))


def frame(dst, src, ethertype, payload):
    """A complete MAC frame, padded to the minimum length, with its FCS."""
    body = bytes(dst) + bytes(src) + ethertype.to_bytes(2, "big") + bytes(payload)
    body = body.ljust(MIN_FRAME - 4, b"\0")
    return body + fcs(body)


def halves(mac_frame):
    """Line level for every half bit time, preamble to the start of idle."""
    out = []
    for b in lsb_first(PREAMBLE + mac_frame):
        out += [1 - b, b]
    return out + [1] * 6 + [0]


def waveform(mac_frame, **kw):
    return edges([0] + halves(mac_frame), HALF_NS, **kw)


@dataclass
class Received:
    raw: bytes                     # MAC frame with FCS
    start_ns: float
    jitter_ns: float
    idl_ns: float                  # high time that ends the frame
    errors: list = field(default_factory=list)


def align(bits):
    """Drop preamble and SFD from decoded bits. Returns the bits after the SFD, or None."""
    for i in range(1, len(bits)):
        if bits[i] == bits[i - 1]:
            return bits[i + 1:] if bits[i] else None
    return None


def check(raw):
    errors = []
    if not MIN_FRAME <= len(raw) <= MAX_FRAME:
        errors.append(f"{len(raw)} byte frame")
    if fcs(raw[:-4]) != raw[-4:]:
        errors.append("bad FCS")
    return errors


def decode(wave):
    """All frames in a recorded waveform."""
    wave, out, i = clean(wave), [], 0
    while i < len(wave):
        if not wave[i][1]:
            i += 1
            continue
        # The first rise is the middle of the first preamble bit, a 1
        t0, bits, worst, errors = wave[i][0], [1], 0.0, []
        mid, idl = True, None                     # is the current edge in the middle of a bit?
        while i + 1 < len(wave):
            width = wave[i + 1][0] - wave[i][0]
            if width > 2.5 * HALF_NS:
                if wave[i][1]:
                    idl = width - (HALF_NS if mid else 0)
                break
            n = 2 if width > 1.5 * HALF_NS else 1
            worst = max(worst, abs(width - n * HALF_NS))
            if n == 2 and not mid:
                errors.append(f"no transition in the middle of bit {len(bits)}")
                break
            i += 1
            mid = mid if n == 2 else not mid
            if mid:
                bits.append(wave[i][1])
        if idl is None:
            errors.append("frame does not end in a high idle pulse")
        elif idl < TP_IDL_NS - TX_JITTER_NS:
            errors.append(f"idle pulse is {idl:.0f} ns")
        body = align(bits)
        if body is None:
            errors.append("no SFD")
            raw = b""
        else:
            if len(bits) - len(body) != 8 * len(PREAMBLE):
                errors.append(f"preamble and SFD are {len(bits) - len(body)} bits")
            if len(body) % 8:
                errors.append(f"{len(body)} bits is not a whole number of bytes")
            raw = from_lsb_first(body)
            errors += check(raw)
        out.append(Received(raw, t0, worst, idl or 0.0, errors))
        i += 1
    return out
