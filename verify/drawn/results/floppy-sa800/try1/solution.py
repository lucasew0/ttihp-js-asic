"""The chip as a Shugart SA800 drive with a single-density disk (TASK.md).

Engine 0 sends the flux pulses, engine 1 hears the steps, the byte-engine makes the track, byte by byte, with all marks and checksums.
The chip's memory holds the contents of one track (four would not fit): the track on which the head is. When the head has moved,
the chip raises its interrupt and the host brings the contents of the new track, 0.6 ms of the 16 ms that the head needs to settle."""
import os

from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

PINS = {"/SELECT": "ui0", "/DIR": "ui1", "/STEP": "ui2",
        "/INDEX": "uio0", "/TRACK00": "uio1", "/READY": "uio2", "/READDATA": "uio3"}

HERE = os.path.dirname(os.path.abspath(__file__))
TURN = 5208                                     # bytes of 32 us in a turn: 166.656 ms
REST = TURN - (40 + 6 + 1 + 26 + 3 * (6 + 1 + 4 + 2 + 11 + 6 + 1 + 128 + 2 + 27))
LEAD = 1562                                     # 50 ms from `insert` to the first index


def read(name):
    with open(os.path.join(HERE, name)) as f:
        return f.read()


def raw(data, clock):
    """A mark as 16 half cells, clock before data, highest bit first; 0 is a pulse"""
    word = 0
    for i in range(7, -1, -1):
        word = word << 2 | (~clock >> i & 1) << 1 | (~data >> i & 1)
    return word


CODE, SYMBOLS = byte_assemble(read("program.byte"), consts={
    "RAW_FC": raw(0xFC, 0xD7), "RAW_FE": raw(0xFE, 0xC7), "RAW_FB": raw(0xFB, 0xC7), "RAW_F8": raw(0xF8, 0xC7),
    "REST": REST, "LEAD": LEAD})
TRACK, IMAGE = SYMBOLS["track"], SYMBOLS["IMAGE"]
BLOCK = 65                                      # words for a sector: deleted, data
assert IMAGE + 3 * BLOCK <= 512

disk = {}                                       # (track, sector) -> words
inserted = False
loaded = None                                   # the track whose contents are in the chip


def block(track, sector):
    return disk.get((track, sector), [0] + [0xE5E5] * 64)


def bring(host, track):
    global loaded
    host.write(R.SRAM_BASE + IMAGE, [w for s in (1, 2, 3) for w in block(track, s)])
    loaded = track


def load(host):
    global inserted, loaded
    disk.clear()
    inserted, loaded = False, None
    select = R.ui(0)
    guard = select | 1 << 5 | 1 << 6            # /SELECT high: let go of the pins
    host.write(R.glob(R.GUARD) + 0, guard | 0b0001 << 12)
    host.write(R.glob(R.GUARD) + 1, guard | 0b0111 << 12)
    host.setup_engine(0, assemble(read("engine0.bit")), div=12,
                      shift=R.shift_cfg(tx_bits=16, tx_lsb=False, autopull=True, autopush=False),
                      lanecfg=R.lane_cfg({0: {"od", "oe"}}))
    host.setup_engine(1, assemble(read("engine1.bit")), div=1,
                      shift=R.shift_cfg(rx_bits=2, rx_lsb=True, autopull=False, autopush=True),
                      lanecfg=R.lane_cfg({0: {"od", "oe"}, 1: {"od", "oe"}, 2: {"od", "oe"}}),
                      lanein0=R.lane_in(R.ui(2), R.ui(1)), lanein1=R.lane_in(select))
    host.write(R.glob(R.CRC0), [15, 0x1021, 0, 0xFFFF, 0])      # 16 bits, fed by the byte-engine, highest bit first
    for pin, engine, lane in ((0, 1, 0), (1, 1, 1), (2, 1, 2), (3, 0, 0)):
        host.write(R.glob(R.G_PINSEL) + R.uio(pin), R.pinsel(engine, lane))
    host.write(R.SRAM_BASE, CODE)


def do(host, command, *args):
    global inserted
    if command == "write_sector":
        track, sector, data, deleted = args
        disk[track, sector] = [int(bool(deleted))] + [data[i] << 8 | data[i + 1] for i in range(0, 128, 2)]
        if inserted:
            follow(host)                        # if the head has just moved, this brings the new contents too
            if track == loaded:
                host.write(R.SRAM_BASE + IMAGE + (sector - 1) * BLOCK, block(track, sector))
    elif command == "insert":
        track, = args
        bring(host, track)
        host.write(R.SRAM_BASE + TRACK, track)
        host.write(R.glob(R.G_CTRL), 0x0103)    # engines 0 and 1 and the byte-engine: the disk turns
        inserted = True
    else:
        raise ValueError(command)


def idle(host):
    host.sleep_us(50)                           # no need to look more often: there are 16 ms
    follow(host)


def follow(host):
    if inserted and host.irq():                 # the head has moved
        host.write(R.glob(R.HOST_IRQ), 0)       # first: a step from now on raises it again
        track = host.read(R.SRAM_BASE + TRACK)
        if track != loaded:
            bring(host, track)
