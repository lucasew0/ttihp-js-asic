"""A strict monitor for 640 x 480 points at 60 Hz, and a reader that knows nothing of the chip's program but the shape of the figures.

It takes the changes of eight pins with their times, complains about every pulse that is not where the standard timing has it, and looks at the colours at the
moments at which a monitor would: 25.175 million times a second, counted from its own mean of the line pulses. Numbers in points and lines, as in the usual tables:
line: 96 pulse, 48 before the picture, 640 picture, 16 behind; picture: 2 lines pulse, 33, 480, 10. Both pulses are low."""

import struct
import zlib

import numpy as np

CLOCK = 1e9 / 60e6
POINT = 1000 / 25.175                                           # ns
HS, VS, COLOURS = 1 << 7, 1 << 3, 0x77


class Complaint(Exception):
    pass


def need(ok, what):
    if not ok:
        raise Complaint(what)


def pictures(changes, skip=1):
    """[(clock, pins)] -> [480 x 640 array of the colour pins] for every whole picture but the first `skip` after
    switching on, or a Complaint"""
    t = np.array([a for a, _ in changes], float) * CLOCK
    v = np.array([b for _, b in changes])
    before = np.concatenate([v[:1], v[:-1]])
    fall = lambda bit: t[(before & bit != 0) & (v & bit == 0)]
    rise = lambda bit: t[(before & bit == 0) & (v & bit != 0)]
    lines, ups, begins, ends = fall(HS), rise(HS), fall(VS), rise(VS)
    need(len(begins) >= 2 + skip and len(lines) > 525, "no pictures")
    period = np.diff(lines)
    need(np.all(abs(period / (800 * POINT) - 1) < 0.005), f"a line of {period.min():.0f} to {period.max():.0f} ns")
    need(np.ptp(period) < 40, f"lines differ by {np.ptp(period):.0f} ns")
    ups = ups[ups > lines[0]]
    n = min(len(ups), len(lines))
    width = ups[:n] - lines[:n]
    need(np.all(abs(width - 96 * POINT) < 200), f"line pulses of {width.min():.0f} to {width.max():.0f} ns")
    out = []
    for a, b in zip(begins[skip:], begins[skip + 1:]):
        k, m = np.searchsorted(lines, [a - 500, b - 500])
        need(m - k == 525, f"{m - k} lines in a picture")
        need(abs(lines[k] - a) < 100, "the picture's pulse is not on the beginning of a line")
        up = ends[ends > a][0]
        need(abs(up - lines[k + 2]) < 100, f"the picture's pulse is {(up - a) / 1000:.1f} us")
        pace = (lines[m] - lines[k]) / 525 / 800                # the monitor's own points, from the mean of the lines
        colour = lambda at: v[np.searchsorted(t, at, "right") - 1] & COLOURS
        grid = lines[k:m, None] + (np.arange(-144, 656) + 144.5) * pace
        c = colour(grid)
        dark = np.ones((525, 800), bool)
        dark[35:515, 144:784] = False
        need(not c[dark].any(), "colour outside the picture (a monitor takes its black there)")
        out.append(c[35:515, 144:784].astype(np.uint8))
    return out


def shapes(figures):
    """{figure: 7 x 5 array} from the drawing"""
    rows = [line.split("|") for line in figures.split()]
    return {f: np.array([[c == "#" for c in row[f]] for row in rows]) for f in range(16)}


def read(picture, figures, count, wide):
    """The lines of figures on a picture, from the top: [(inverted?, "12AB..")]. `count`: words in a line, `wide`: clocks for one point of a letter.
    As `look`; like an eye it moves a little to the left or right until the figures are sharp"""
    why = []
    for shift in (-1, -0.5, -1.5, 0, 0.5, -2, 1):
        try:
            return look(picture, figures, 32 * count, wide / 60e6 * 25.175e6, shift)
        except Complaint as e:
            why.append(e)
    raise why[0]


def look(picture, figures, points, wide, shift, high=4):
    """`points` in a line, each `wide` and `high`. A line that is empty is left out. The lines' places are looked for, every point of a letter is looked at in its middle, and a figure must be right in every one"""
    on = picture > 0
    need(set(np.unique(picture)) <= {0, 0x77}, "a colour that nobody asked for")
    ys, xs = np.nonzero(on)
    if not len(ys):
        return []
    known, out = shapes(figures), []
    left = (640 - points * wide) / 2 + shift
    top = (480 - 57 * high) // 2 + high
    for row in range(7):
        y = top + 8 * high * row
        cell = lambda gy, gx: on[int(y + (gy + 0.5) * high), int(round(left + (gx + 0.5) * wide))]
        bits = np.array([[cell(gy, gx) for gx in range(points)] for gy in range(8)])
        inverted = bool(bits[7].any())
        end = int(np.nonzero(bits[7])[0].max()) + 1 if inverted else points
        need(end % 32 == 0 and (not inverted or bits[7, :end].all()), "a ragged strip")
        bits[:, :end] ^= inverted
        text = ""
        for w in range(points // 32):
            for f in range(4):
                x = 32 * w + 2 + 7 * f
                box = bits[:7, x:x + 5]
                if not box.any() and not (inverted and x < end):
                    text += " "
                    continue
                fits = [k for k, s in known.items() if np.array_equal(s, box)]
                need(len(fits) == 1, f"not a figure in line {row}: {box.astype(int).tolist()}")
                text += f"{fits[0]:X}"
        rest = bits[:7].copy()
        for w in range(points // 32):
            for f in range(4):
                rest[:, 32 * w + 2 + 7 * f:32 * w + 7 + 7 * f] = False
        need(not rest.any(), "points between the figures")
        if text.strip():
            need(" " not in text.rstrip(), "a gap in a line")
            out.append((inverted, text.rstrip()))
    drawn = np.zeros_like(on)
    drawn[top:top + 56 * high] = True
    need(not (on & ~drawn).any(), "something beside the lines")
    return out


def png(picture, path, tint=None):
    """For people: `tint` as (r, g, b) for what is lit"""
    lit = np.array(tint or (255, 255, 255), np.uint8)
    rgb = (picture > 0)[..., None] * lit
    raw = b"".join(b"\0" + row.tobytes() for row in rgb.astype(np.uint8))
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    head = struct.pack(">IIBBBBB", picture.shape[1], picture.shape[0], 8, 2, 0, 0, 0)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", head) + part(b"IDAT", zlib.compress(raw, 9)) + part(b"IEND", b""))
