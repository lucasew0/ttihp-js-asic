"""Four wires as the chip sees them -> scope/picture.png     python scope/draw.py SEED"""

import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

from scope import Scope  # noqa: E402  (first: it sets the paths)
from doctor import Doctor  # noqa: E402
from patient import patient  # noqa: E402

SHOWN = {0: "Good pull-up", 2: "Pull-up too weak", 4: "Device of a lower voltage", 6: "Somebody else holds the wire up"}
W, H, X, Y = 640, 400, 90, 80                                   # one curve and the room around it


def panel(seed, i, title):
    _, _, wire, pulse, _ = patient(seed, i, f"{seed}/{i // 7}")
    d = Doctor(Scope(wire))
    x = d.look(pulse)
    p = next((c for c in (d.s.curve("rise", div=v) for v in (1, 4, 16)) if c and 64 * c.tick > 0.8 * pulse), None) or x["picture"]
    mean = (x["high"] + x["low"]) / 2
    big = Image.new("RGB", (W + X + 40, H + Y + 70), "white")
    g = ImageDraw.Draw(big)
    font = lambda n: ImageFont.truetype("DejaVuSans.ttf", n)
    y = lambda v: Y + H * (1.15 - v) / 1.35
    g.rectangle((X, Y, X + W, Y + H), fill="#0f1a17")
    for v in (0, 0.5, 1):
        g.line((X, y(v), X + W, y(v)), fill="#35514a")
        g.text((X - 12, y(v)), f"{3.3 * v:.1f} V", "#333333", font(20), "rm")
    for k in range(1, 8):
        g.line((X + W * k / 8, Y, X + W * k / 8, Y + H), fill="#22342f")
    top, low = d.top(p, mean), d.bottom(p, mean)                # what lies between was seen sometimes
    for i_ in range(64):
        a, b = X + i_ * W / 64, X + (i_ + 1) * W / 64 - 1
        g.rectangle((a, y(top[i_]), b, max(y(low[i_]), y(top[i_]))), fill="#3d4a33")
        for v in (top, low):
            before = v[max(i_ - 1, 0)]
            g.rectangle((a, y(max(v[i_], before)) - 4, b, y(min(v[i_], before)) + 4) if abs(v[i_] - before) < 0.5 else (a, y(v[i_]) - 4, b, y(v[i_]) + 4), fill="#ffd166")
    g.text((X, 14), title, "#111111", font(26))
    g.text((X, 46), f"Diagnosis: {x['word']}", "#0b6e4f" if x["word"] == "fine" else "#b3261e", font(22))
    g.text((X, Y + H + 10), "the edge", "#333333", font(20))
    g.text((X + W, Y + H + 10), f"{64 * p.tick / 1000:.1f} µs later", "#333333", font(20), "ra")
    return big


if __name__ == "__main__":
    parts = [panel(sys.argv[1], i, t) for i, t in SHOWN.items()]
    w, h = parts[0].size
    out = Image.new("RGB", (2 * w, 2 * h), "white")
    for k, x in enumerate(parts):
        out.paste(x, (k % 2 * w, k // 2 * h))
    out.save(os.path.join(HERE, "picture.png"), optimize=True)
