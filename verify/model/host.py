"""Golden model of the host port: an SPI mode 0 target that turns bytes into bus accesses.

    0x02 addr_hi addr_lo  hi lo  hi lo ...      write words from addr on
    0x03 addr_hi addr_lo  (any)  hi lo ...      read words from addr on
    0x12, 0x13                                  the same, but every word at the same address, for a queue
    0x0A, 0x0B, 0x1A, 0x1B                      the same four, but MISO moves when SCK rises
Only the first word of a read is a real read; the ones after it are fetched ahead (`spec`). From a queue a word is fetched
ahead first and then taken, by a real read, with its first bit. The first four bytes on MISO are the greeting."""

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

    def means(self, cmd):
        """(read, write, same address, early) of a command byte"""
        ours = pick((cmd & 0xE6) == 2, 1, 0)
        return ours & cmd & 1, ours & ((cmd & 1) ^ 1), (cmd >> 4) & 1, ours & (cmd >> 3) & 1

    def step(self, sck, csn, mosi, valid, data, greet=0):
        rise, fall = sck & (self.sck_d ^ 1), self.sck_d & (sck ^ 1)
        ready, hello = self.fetched, [(greet >> k) & 255 for k in (24, 16, 8, 0)]
        self.sck_d, self.req = sck, 0
        self.fetched = pick(valid, data, self.fetched)
        if csn:
            self.bits = self.count = 0
            self.shift_out = hello[0]
            return
        byte = ((self.shift_in << 1) | mosi) & 255
        if rise:
            n, bit = self.count, self.bits
            early = self.means(byte)[3] if n == 0 and bit == 7 else self.means(self.cmd)[3] if n != 0 else 0
            ready_addr = self.next_addr
            was = self.cmd
            self.shift_in, self.bits = byte, (bit + 1) & 7
            if bit == 7:
                self.byte_done(byte)
            read, _, same, _ = self.means(was)
            if bit == 0 and n >= 4 and read == 1 and same == 1:       # its first bit takes the word, the ninth looks at the next
                self.req, self.we, self.addr, self.spec = 1, 0, ready_addr, n & 1
            if early:
                self.send(bit == 7, n + 1, was, ready, hello, pick(bit == 7, (ready_addr & 0xFF00) | byte, ready_addr), ready_addr)
        elif fall:
            # the last bit of byte 0 already waits for the rise if the command is an early one: nobody can read that byte then
            early = (self.means(byte)[3] if self.bits == 7 else 0) if self.count == 0 else self.means(self.cmd)[3]
            if not early:
                self.send(self.bits == 0, self.count, self.cmd, ready, hello, self.next_addr, self.next_addr)

    def send(self, begins, n, cmd, ready, hello, queue, ahead):
        """The next bit, or the first one of byte `n`"""
        read, write, same, early = self.means(cmd)
        if not begins:
            self.shift_out = (self.shift_out << 1) & 255
        elif n < 4:
            self.shift_out = pick(n == 0, hello[0], pick(n == 1, hello[1], pick(n == 3, hello[3], hello[2])))
            if n == 2 and early == 1 and write == 1:
                self.shift_out = hello[0]
            if n == 3 and read == 1 and same == 1:
                self.req, self.we, self.addr, self.spec = 1, 0, queue, 1
        elif read:
            if n & 1:
                self.shift_out = self.current & 255
            else:
                self.current, self.shift_out = ready, ready >> 8
                if same == 0:
                    self.request(0, ahead, spec=1)
        else:
            self.shift_out = (self.shift_out << 1) & 255

    def byte_done(self, byte):
        n = self.count
        read, write, same, _ = self.means(self.cmd)
        self.count = pick(n == 15, 14, n + 1)
        if n == 0:
            self.cmd = byte
        elif n == 1:
            self.next_addr = (byte << 8) | (self.next_addr & 255)
        elif n == 2:
            addr = (self.next_addr & 0xFF00) | byte
            self.next_addr = addr
            if read:
                self.we, self.addr, self.spec = 0, addr, 0      # of a queue nothing is asked for yet
                if same == 0:
                    self.request(0, addr, spec=0)
        elif write:
            if n & 1:
                self.high = byte
            else:
                addr = self.next_addr
                self.request(1, addr, data=(self.high << 8) | byte)
                if same:
                    self.next_addr = addr
