"""Builds the benchmark icon: the iRacing logo with an orange speedometer badge.
Writes irbench/assets/app.ico (all Windows sizes), icon_256.png and logo_badge.png."""
import math
from PIL import Image, ImageDraw

SRC = "irbench/assets/logo.png"
ORANGE, ORANGE2, DARK, WHITE = (255, 90, 31), (255, 176, 46), (12, 14, 19), (255, 255, 255)


def badge(size):
    """Speedometer badge, drawn 4x large then shrunk for smooth edges."""
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, S - 1, S - 1), fill=DARK)                                  # dark ring
    m = int(S * 0.07)
    d.ellipse((m, m, S - 1 - m, S - 1 - m), fill=ORANGE)
    # gauge arc from 150 deg to 390 deg
    r0 = int(S * 0.22)
    box = (r0, r0, S - r0, S - r0)
    d.arc(box, 150, 390, fill=WHITE, width=max(2, int(S * 0.075)))
    # ticks
    c = S / 2
    for a in range(150, 391, 40):
        t = math.radians(a)
        r1, r2 = S * 0.36, S * 0.30
        d.line((c + r1 * math.cos(t), c + r1 * math.sin(t), c + r2 * math.cos(t), c + r2 * math.sin(t)),
               fill=DARK, width=max(1, int(S * 0.03)))
    # needle pointing high (fast)
    t = math.radians(330)
    d.line((c, c, c + S * 0.30 * math.cos(t), c + S * 0.30 * math.sin(t)), fill=DARK, width=max(2, int(S * 0.07)))
    hub = S * 0.08
    d.ellipse((c - hub, c - hub, c + hub, c + hub), fill=DARK)
    return im.resize((size, size), Image.LANCZOS)


def icon(size):
    logo = Image.open(SRC).convert("RGBA")
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    lw = int(size * 0.92)
    lh = int(lw * logo.height / logo.width)
    lg = logo.resize((lw, lh), Image.LANCZOS)
    canvas.paste(lg, (0, int(size * 0.04)), lg)
    b = badge(int(size * 0.56))
    canvas.alpha_composite(b, (size - b.width, size - b.height))
    return canvas


if __name__ == "__main__":
    big = icon(256)
    big.save("irbench/assets/icon_256.png")
    big.save("irbench/assets/app.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    # sidebar logo: logo with a smaller badge
    logo = Image.open(SRC).convert("RGBA")
    W, H = logo.width * 2, logo.height * 2
    side = Image.new("RGBA", (W + 40, H + 30), (0, 0, 0, 0))
    lg = logo.resize((W, H), Image.LANCZOS)
    side.paste(lg, (0, 0), lg)
    b = badge(int(H * 0.62))
    side.alpha_composite(b, (side.width - b.width, side.height - b.height))
    side.save("irbench/assets/logo_badge.png")
    print("ok", side.size)
