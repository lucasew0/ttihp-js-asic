"""What people who took odd devices apart wrote about the wires, and the messages they recorded, as posted. Read Dec 28 2026.

Nothing here comes from a data sheet. A checksum that fits every message of a device is the witness that the reading is right:
`python recordings.py` checks that, and `python recordings.py --find` looks for the e-bike's checksum, which the README does not name."""

SOURCES = dict(
    bike="github.com/void-spark/SpartaIonStuff (README): Sparta Ion e-bike, 'Bow-Bus'",
    washer="github.com/hn/bsh-home-appliances (README): Bosch and Siemens washing machines, 'D-Bus-2'",
    lg="github.com/JanM321/esphome-lg-controller (protocol.md): LG air conditioner, wall controller",
    midea="community.home-assistant.io/t/992233: Senville and Midea heat pump, 'S1S2'",
    xye="community.home-assistant.io/t/857679: Midea air conditioner, 'XYE'",
    printer="newscrewdriver.com, Dec 26 2023: Canon Pixma MX340, button panel",
    tool="eevblog.com, greenworks-60v-battery-ohm-terminal, replies 50 to 73: tool battery",
    steps="forum.arduino.cc/t/1235523: a wire in steps of 100 us, device not named",
    fan="eevblog.com, reverse-engineering-proprietary-1-wire-automotive-protocol-(bldc-fan): seat fan of a car",
    treadmill="forum.allaboutcircuits.com/threads/201499: display board of a treadmill",
)


def many(text):
    return [bytes.fromhex(x.replace("-", "").replace(".", "").replace(":", "")) for x in text.split()]


# 10 starts a message and is doubled inside one; then target and kind (0 your turn, 1 ask, 2 answer, 3 pong, 4 ping), sender and length
BIKE = many("""10-20-68 10-0420-cc 10-2300-ab 10-c121-2203-0e 10-22c2-220014-94 10-c120-04-d3 10-22c0-04-61 10-c100-20-03
    10-02c8-200506000000002306-0a 10-c122-250408-84 10-22c0-25-29 10-c129-260c0cc361c000f09104-65 10-c129-270330c00000003cccc0-d4
    10-22c0-27-48 10-c121-2280-5f 10-22c2-220001-0a 10-c121-220b-c9 10-22c2-2202de-db 10-0123-08484d00-10
    10-220c-0800484d02000000030000039f-7d 10-0128-0994b009c414b100f1-86 10-2201-0900-d6 10-0120-30-14 10-2200-30-8b
    10-0121-3100-22 10-2200-31-1a 10-0120-32-75 10-2200-32-ea 10-0120-33-e4 10-2200-33-7b 10-0121-3401-7f""")
# Who asks what, and the recorded answer. (The README's answer to 34 is that to 33 once more, so it is left out.)
BIKE_TALK = [(BIKE[a], BIKE[b]) for a, b in ((1, 2), (5, 6), (7, 8), (9, 10), (12, 13), (14, 15), (16, 17), (18, 19), (20, 21), (22, 23), (24, 25),
                                            (26, 27), (28, 29))]

# Length, target and subject, that many bytes, CRC; then the target answers one byte: its number and A
WASHER = [(m, a[0]) for m, a in zip(*[iter(many("""
    040fe7000102a5ec 0a 030fe000009a0d 0a 041fe80001027558 1a 041fe0010102c7ab 1a 040fe7000202f0bf 0a 041fe8000202200b 1a 020fefffdf25 0a
    0313150000c63a 1a 040fe7003203e50b 0a 04261701252533fe 2a 032213010abcbc 2a 121213000400010100000000010400000100015ae805 1a
    0514100500ff01ce43 1a 0314100404f0a7 1a 0314100689d6e0 1a 0314100800f54e 1a 051410074000013d79 1a 0414100900000ecb 1a
    06261200020200005dd4 2a"""))] * 2)]

LG = many("ae803c0f17002a740200120413 cf00123456000000000000003e cf009876540000000000000064 cf00abcdef0000000000000063")
MIDEA = many("A00001200C120F000077742604B5010001001D51 A00100200C11010F000000170F6C60190000E7B4")
XYE = many("""AA:C6:00:00:00:00:00:00:00:00:02:15:00:39:EA:55 AA:C6:00:00:00:00:00:00:00:00:06:15:00:39:E6:55
    AA:C6:00:00:00:00:00:00:00:00:06:14:00:39:E7:55 AA:C6:00:00:00:00:00:00:80:00:06:15:00:39:66:55
    AA:C3:00:00:00:00:84:80:CF:00:00:00:00:3C:2E:55 AA:C3:00:00:00:00:84:01:56:00:00:00:00:3C:26:55
    AA:C0:00:00:00:00:30:14:84:80:15:52:62:00:3C:FF:00:00:00:00:00:00:00:00:00:00:00:14:E0:01:FF:55
    AA:C0:00:00:00:00:30:14:84:80:15:52:54:00:4E:FF:00:00:00:00:00:00:00:00:00:00:00:14:E0:01:FB:55
    AA:C4:00:00:00:00:00:00:00:30:98:00:00:00:01:20:84:80:CD:BC:D6:44:00:00:FF:00:80:80:80:80:AD:55
    AA:C0:00:00:00:00:30:14:00:00:16:52:52:00:34:FF:00:00:00:00:00:00:00:00:00:00:00:14:E0:01:1A:55""")
PRINTER = ["11001001"]                                          # the Back button, in the order of the wire
TOOL = ["0" * 24, "011000001000000011100000", "101000000101000011110000", "111000000000000011100000",      # the battery: X, A, B, C
        "111000001110100001111000", "1011010001001011"]                                                   # another battery, and its tool
STEPS = ["11010011", "01100001", "01100010", "01100011", "01100100"]


def crc(data, width, poly, start=0, reflect=False):
    """`poly` and the value as the register holds them: turned round if the least significant bit goes first."""
    v, top = start, 1 << width - 1
    for byte in data:
        for i in range(8):
            if reflect:
                v = v >> 1 ^ (poly if (v ^ byte >> i) & 1 else 0)
            else:
                v = (v << 1 & (top << 1) - 1) ^ (poly if (v >> width - 1 ^ byte >> 7 - i) & 1 else 0)
    return v


GOOD = dict(                                                    # is this message whole?
    bike=lambda m: crc(m, 8, 0xA1, 0x07, True) == 0,            # x^8+x^7+x^2+1, low bit first, from 07; the README does not say
    washer=lambda m: crc(m, 16, 0x1021) == 0,                   # XMODEM over everything, length too, high byte first
    lg=lambda m: (sum(m[:12]) & 255 ^ 0x55) == m[12],           # the sum is cut to 8 bits
    midea=lambda m: crc(m, 16, 0xA001, 0xFFFF, True) == 0,      # Modbus
    xye=lambda m: sum(m) & 255 == 255,                          # what the poster's formula means if AA and 55 are not in its sum
)
MESSAGES = dict(bike=BIKE, washer=[m for m, _ in WASHER], lg=LG, midea=MIDEA, xye=XYE)


def find(messages):
    """Every CRC of 8 bits, start value and bit order that fits all messages."""
    return [(poly, start, reflect) for reflect in (False, True) for poly in range(256) if poly & (128 if reflect else 1) for start in range(256)
            if all(crc(m, 8, poly, start, reflect) == 0 for m in messages)]


if __name__ == "__main__":
    import sys
    if "--find" in sys.argv:
        for poly, start, reflect in find(BIKE):
            print(f"polynomial {poly:02x}, start {start:02x}, {'least' if reflect else 'most'} significant bit first: all {len(BIKE)} messages")
    for name, good in GOOD.items():
        print(f"{name:7} {sum(map(good, MESSAGES[name]))} of {len(MESSAGES[name])} whole   {SOURCES[name]}")
