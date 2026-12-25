"""CAN 2.0 A/B frames on a wired-AND bus. ISO 11898-1. 0 is dominant, 1 is recessive."""

from dataclasses import dataclass, field

from .line import clean, crc_bits, edges, msb_first, to_int

CRC_POLY = 0x4599
EOF_BITS, IFS_BITS = 7, 3


@dataclass(frozen=True)
class Frame:
    id: int
    data: bytes = b""
    ext: bool = False
    rtr: bool = False
    dlc: int = None                # only differs from len(data) for remote frames

    @property
    def length(self):
        return len(self.data) if self.dlc is None else self.dlc

    def header_and_data(self):
        """SOF up to the end of the data field, unstuffed."""
        rtr = int(self.rtr)
        if self.ext:
            bits = [0] + msb_first(self.id >> 18, 11) + [1, 1] + msb_first(self.id & 0x3FFFF, 18) + [rtr, 0, 0]
        else:
            bits = [0] + msb_first(self.id, 11) + [rtr, 0, 0]
        bits += msb_first(self.length, 4)
        if not self.rtr:
            for b in self.data:
                bits += msb_first(b, 8)
        return bits

    def unstuffed(self):
        """SOF up to the end of the CRC sequence."""
        b = self.header_and_data()
        return b + msb_first(crc_bits(b, 15, CRC_POLY, 0), 15)

    def wire(self, ack=False):
        """Every bit as sent, SOF to end of frame. `ack` is the level seen in the ACK slot."""
        return stuff(self.unstuffed()) + [1, 0 if ack else 1, 1] + [1] * EOF_BITS


def stuff(bits):
    """Insert the opposite bit after five equal bits; stuffed bits count towards the next run."""
    out, run = [], 0
    for b in bits:
        run = run + 1 if out and out[-1] == b else 1
        out.append(b)
        if run == 5:
            out.append(1 - b)
            run = 1
    return out


def waveform(frame, bitrate, ack=False, **kw):
    return edges(frame.wire(ack) + [1] * IFS_BITS, 1e9 / bitrate, **kw)


class Receiver:
    """Bit-at-a-time CAN receiver. Feed sampled bus bits from SOF on.

    `state` is "body" (stuffed part), "crc_delim", "ack", "ack_delim", "eof" or "done"."""

    def __init__(self):
        self.bits, self.last, self.run = [], None, 0
        self.state, self.need, self.errors = "body", None, []
        self.acked, self.eof = None, 0
        self.wire_bits = 0
        self.stuffed_pending = False

    def _length(self):
        b = self.bits
        if len(b) < 14:
            return None
        hdr = 39 if b[13] else 19                 # IDE bit chooses the format
        if len(b) < hdr:
            return None
        rtr = b[32] if b[13] else b[12]
        dlc = to_int(b[hdr - 4:hdr])
        return hdr + (0 if rtr else 8 * min(dlc, 8)) + 15

    def push(self, bit):
        self.wire_bits += 1
        if self.state == "body":
            if self.run == 5:
                if bit == self.last:
                    self.errors.append(f"stuff error at wire bit {self.wire_bits}")
                    self.state = "done"
                    return
                self.last, self.run = bit, 1
            else:
                self.run = self.run + 1 if bit == self.last else 1
                self.last = bit
                self.bits.append(bit)
                self.need = self._length()
            if self.need == len(self.bits) and self.run != 5:
                self.state = "crc_delim"
                if crc_bits(self.bits, 15, CRC_POLY, 0):
                    self.errors.append("CRC error")
        elif self.state == "crc_delim":
            if not bit:
                self.errors.append("dominant CRC delimiter")
            self.state = "ack"
        elif self.state == "ack":
            self.acked = not bit
            self.state = "ack_delim"
        elif self.state == "ack_delim":
            if not bit:
                self.errors.append("dominant ACK delimiter")
            self.state = "eof"
        elif self.state == "eof":
            if not bit:
                self.errors.append("dominant bit in end of frame")
                self.state = "done"
            self.eof += 1
            if self.eof == EOF_BITS:
                self.state = "done"

    @property
    def frame(self):
        b = self.bits
        if self.need is None or len(b) < self.need:
            return None
        ext = bool(b[13])
        ident = to_int(b[1:12])
        if ext:
            ident = (ident << 18) | to_int(b[14:32])
        hdr = 39 if ext else 19
        rtr = bool(b[32] if ext else b[12])
        dlc = to_int(b[hdr - 4:hdr])
        body = b[hdr:self.need - 15]
        data = bytes(to_int(body[i:i + 8]) for i in range(0, len(body), 8))
        return Frame(ident, data, ext, rtr, dlc if rtr else None)


@dataclass
class Received:
    frame: Frame
    acked: bool
    start_ns: float
    jitter_ns: float
    errors: list = field(default_factory=list)


def parse_bits(bits):
    """One frame from sampled bus bits that start at SOF."""
    rx = Receiver()
    for b in bits:
        if rx.state == "done":
            break
        rx.push(b)
    if rx.state != "done":
        rx.errors.append(f"frame stops in {rx.state}")
    return rx


def decode(wave, bitrate, sample_point=0.75, sjw=0.2):
    """All frames in a recorded bus waveform, with hard sync at SOF and resync on falling edges."""
    wave, bit = clean(wave), 1e9 / bitrate

    out, i = [], 0
    while i < len(wave):
        if wave[i][1] != 0:
            i += 1
            continue
        t0, rx, origin, worst = wave[i][0], Receiver(), wave[i][0], 0.0
        level, j = 0, i + 1                       # j: next edge
        while rx.state != "done":
            sample = origin + sample_point * bit
            while j < len(wave) and wave[j][0] <= sample:
                err = wave[j][0] - origin
                if err > bit / 2:
                    err -= bit
                worst = max(worst, abs(err))
                if wave[j][1] == 0:               # recessive to dominant: resynchronise
                    origin += max(-sjw * bit, min(sjw * bit, err))
                    sample = origin + sample_point * bit
                level = wave[j][1]
                j += 1
            # an early edge after this sample point belongs to the next bit
            rx.push(level)
            origin += bit
            if j < len(wave) and wave[j][0] < origin:
                err = wave[j][0] - origin
                worst = max(worst, abs(err))
                if wave[j][1] == 0:
                    origin += max(-sjw * bit, err)
                level = wave[j][1]
                j += 1
        out.append(Received(rx.frame, rx.acked, t0, worst, rx.errors))
        i = j
    return out
