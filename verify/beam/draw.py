"""What the monitor shows with four kinds of wiring -> beam/picture.png     python beam/draw.py SEED"""

import os
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

from show import sweep, turn, visit  # noqa: E402  (first: it sets the paths)
import monitor  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

SHOWN = {1: "Good wire", 2: "Pull-up too weak", 4: "Device of a lower voltage", 6: "Somebody else holds the wire up"}


def panel(a):
    seed, i, title = a
    *_, pulse, _, b = visit(seed, i)
    turn(b, 1.6 * pulse)
    sweep(b)
    p = monitor.pictures(b.film(55))[-1] > 0
    out = Image.new("RGB", (680, 560), "white")
    g = ImageDraw.Draw(out)
    g.text((20, 12), title, "#111111", ImageFont.truetype("DejaVuSans.ttf", 26))
    screen = Image.new("RGB", (640, 480), "#0b1210")
    screen.paste("#7dffa0", (0, 0), Image.fromarray(p.astype("uint8") * 255))
    out.paste(screen, (20, 56))
    return out


if __name__ == "__main__":
    with Pool(4) as pool:
        parts = pool.map(panel, [(sys.argv[1], i, t) for i, t in SHOWN.items()])
    out = Image.new("RGB", (1360, 1120), "white")
    for k, x in enumerate(parts):
        out.paste(x, (k % 2 * 680, k // 2 * 560))
    out.save(os.path.join(HERE, "picture.png"), optimize=True)
    print("written: beam/picture.png")
