"""Golden model of the host port: an SPI mode 0 target that turns bytes into bus accesses.

    0x02 addr_hi addr_lo  hi lo  hi lo ...      write words from addr on
    0x03 addr_hi addr_lo  (any)  hi lo ...      read words from addr on
Only the first word of a read is a real read; the ones after it are fetched ahead (`spec`)."""

from dataclasses import dataclass

from lib.sym import pick

WRITE, READ = 2, 3


@dataclass
class HostPort:
    sck_d: int = 0
    bits: int = 0           # bits received of the current byte
    count: int = 0          # bytes received; stays at 14 or 15 when there are more, even or odd
    shift_in: int = 0
    shift_out: int = 0
    cmd: int = 0
    high: int = 0           # first byte of a word being written
    next_addr: int = 0
    fetched: int = 0        # last word read from the bus
    current: int = 0        # word being sent
    req: int = 0
    we: int = 0
    addr: int = 0
    data: int = 0
    spec: int = 0

    @property
    def miso(self):
        return self.shift_out >> 7

    def request(self, we, addr, spec=None, data=None):
        self.req, self.we, self.addr = 1, we, addr
        self.next_addr = (addr + 1) & 0xFFFF
        if spec is not None:
            self.spec = spec
        if data is not None:
            self.data = data

    def step(self, sck, csn, mosi, valid, data):
        rise, fall = sck & (self.sck_d ^ 1), self.sck_d & (sck ^ 1)
        ready = self.fetched
        self.sck_d, self.req = sck, 0
        self.fetched = pick(valid, data, self.fetched)
        if csn:
            self.bits = self.count = self.shift_out = 0
        elif rise:
            byte = ((self.shift_in << 1) | mosi) & 255
            self.shift_in = byte
            self.bits = (self.bits + 1) & 7
            if self.bits == 0:
                self.byte_done(byte)
        elif fall:
            if self.bits == 0 and self.cmd == READ and self.count >= 4:
                if self.count & 1 == 0:         # a word starts: send its high byte, fetch the next
                    self.current, self.shift_out = ready, ready >> 8
                    self.request(0, self.next_addr, spec=1)
                else:
                    self.shift_out = self.current & 255
            else:
                self.shift_out = (self.shift_out << 1) & 255

    def byte_done(self, byte):
        n = self.count
        self.count = pick(n == 15, 14, n + 1)
        if n == 0:
            self.cmd = byte
        elif n == 1:
            self.next_addr = (byte << 8) | (self.next_addr & 255)
        elif n == 2:
            addr = (self.next_addr & 0xFF00) | byte
            self.next_addr = addr
            if self.cmd == READ:
                self.request(0, addr, spec=0)
        elif self.cmd == WRITE:
            if n & 1:
                self.high = byte
            else:
                self.request(1, self.next_addr, data=(self.high << 8) | byte)
