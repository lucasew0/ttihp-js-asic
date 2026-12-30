"""An independent golden 8b/10b codec (Widmer & Franaszek, IBM 1983; ANSI/IEEE line code of PCIe, SATA,
Gigabit Ethernet). Written here from the published sub-block tables to judge the chip's firmware codec; no
code borrowed. Symbols are 10 bits in transmit order abcdei fghj, a first. Running disparity RD is -1 or +1."""

# 5b/6b: low 5 bits EDCBA -> abcdei, (RD-1, RD+1)
SIX = {
 0:("100111","011000"), 1:("011101","100010"), 2:("101101","010010"), 3:("110001","110001"),
 4:("110101","001010"), 5:("101001","101001"), 6:("011001","011001"), 7:("111000","000111"),
 8:("111001","000110"), 9:("100101","100101"),10:("010101","010101"),11:("110100","110100"),
 12:("001101","001101"),13:("101100","101100"),14:("011100","011100"),15:("010111","101000"),
 16:("011011","100100"),17:("100011","100011"),18:("010011","010011"),19:("110010","110010"),
 20:("001011","001011"),21:("101010","101010"),22:("011010","011010"),23:("111010","000101"),
 24:("110011","001100"),25:("100110","100110"),26:("010110","010110"),27:("110110","001001"),
 28:("001110","001110"),29:("101110","010001"),30:("011110","100001"),31:("101011","010100"),
}
# 3b/4b: high 3 bits HGF -> fghj, (RD-1, RD+1); index 7 is the primary P7
FOUR = {
 0:("1011","0100"),1:("1001","1001"),2:("0101","0101"),3:("1100","0011"),
 4:("1101","0010"),5:("1010","1010"),6:("0110","0110"),7:("1110","0001"),
}
A7 = ("0111", "1000")                     # alternate D.x.A7 (RD-1 col has disp +2, RD+1 col disp -2)
K28_5 = ("001111","1010","110000","0101")  # the comma symbol: (abcdei-, fghj-, abcdei+, fghj+)


def disp(s):
    return s.count("1") - s.count("0")


def enc_byte(val, rd):
    """Encode a data byte D.x.y. Returns (10-bit string, new rd)."""
    low, high = val & 0x1F, (val >> 5) & 7
    m6, p6 = SIX[low]
    cw6 = m6 if rd < 0 else p6
    rd6 = rd if disp(cw6) == 0 else -rd
    if high == 7:
        alt = (rd6 < 0 and low in (17, 18, 20)) or (rd6 > 0 and low in (11, 13, 14))
        m4, p4 = A7 if alt else FOUR[7]
    else:
        m4, p4 = FOUR[high]
    cw4 = m4 if rd6 < 0 else p4
    rd4 = rd6 if disp(cw4) == 0 else -rd6
    return cw6 + cw4, rd4


def enc_comma(rd):
    a, f, A, F = K28_5
    cw = (a + f) if rd < 0 else (A + F)
    return cw, -rd                         # K28.5 has disparity +-2


# K28.y: the 4b half after 001111 (its complement after 110000). K23.7, K27.7, K29.7 and K30.7 are the data 6b with A7
K28 = ("0100", "1001", "0101", "0011", "0010", "1010", "0110", "1000")
CONTROL = tuple(28 | y << 5 for y in range(8)) + tuple(x | 7 << 5 for x in (23, 27, 29, 30))


def enc_k(val, rd):
    """Encode one of the twelve control symbols K.x.y. Returns (10-bit string, new rd)."""
    assert val in CONTROL
    low, high = val & 0x1F, val >> 5
    if low == 28:
        cw = "001111" + K28[high]
        cw = cw if rd < 0 else "".join("10"[int(c)] for c in cw)
    else:
        cw = SIX[low][rd > 0]
        cw += A7[rd < 0]                    # the 6b half turned the disparity over
    return cw, rd if disp(cw) == 0 else -rd


class Listener:
    """A strict receiver: which symbols may come next follows from the encoder alone. Returns (byte, is control, is wrong) for each symbol."""

    def __init__(self, rd=-1):
        self.rd = rd
        self.may = {r: {**{enc_byte(b, r)[0]: (b, 0) for b in range(256)}, **{enc_k(k, r)[0]: (k, 1) for k in CONTROL}} for r in (-1, 1)}

    def hear(self, sym):
        got = self.may[self.rd].get(sym)
        for half in (sym[:6], sym[6:]):     # after a wrong symbol the disparity follows what was on the wire
            d = disp(half)
            self.rd = self.rd if d == 0 else 1 if d > 0 else -1
        return (*got, 0) if got else (None, 0, 1)


# reverse maps (both columns decode to the same data value)
_R6, _R4 = {}, {}
for v, (m, p) in SIX.items():
    _R6[m] = v; _R6[p] = v
for v, (m, p) in FOUR.items():
    _R4[m] = v; _R4[p] = v
_R4[A7[0]] = 7; _R4[A7[1]] = 7
COMMA = {K28_5[0] + K28_5[1], K28_5[2] + K28_5[3]}


def dec_sym(sym):
    """Decode one aligned 10-bit string. Returns ('D', byte) or ('K', 'comma') or ('?', None)."""
    if sym in COMMA:
        return "K", "comma"
    six, four = sym[:6], sym[6:]
    if six in _R6 and four in _R4:
        return "D", _R6[six] | (_R4[four] << 5)
    return "?", None
