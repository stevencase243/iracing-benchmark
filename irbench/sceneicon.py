"""Makes the bright scene icons: the track map with the conditions written over it, like 3DMark's scene tiles.

    python -m irbench.sceneicon <track map image> <out.png> "DAYTONA" "Night" "Rain" 60

The track map can be any picture of the layout (a Wikipedia/Commons map works well): the thickest dark line
is kept and the labels, corner numbers and thin lines are dropped. Only Pillow is needed."""
import math
import random
import sys
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path(r"C:\Windows\Fonts")
SIZE = 512

# background top/bottom colours and glow colour, by time of day and weather
THEMES = {
    ("night", "rain"): ((10, 22, 58), (0, 128, 160), (64, 224, 255)),
    ("night", "dry"): ((22, 10, 52), (120, 32, 150), (255, 110, 230)),
    ("day", "rain"): ((40, 62, 92), (60, 130, 190), (170, 230, 255)),
    ("day", "dry"): ((255, 90, 31), (255, 190, 50), (255, 245, 200)),
    ("dusk", "dry"): ((60, 20, 70), (255, 100, 60), (255, 200, 120)),
    ("dusk", "rain"): ((40, 30, 70), (200, 90, 90), (255, 190, 160)),
}


def _font(size, bold="seguibl.ttf"):
    try:
        return ImageFont.truetype(str(FONTS / bold), size)
    except OSError:
        return ImageFont.load_default()


def outline(path, thickness=5):
    """White-on-black mask of the track line only."""
    im = Image.open(path).convert("RGBA")
    flat = Image.new("RGBA", im.size, (255, 255, 255, 255))
    flat.alpha_composite(im)
    g = flat.convert("L")
    mask = g.point(lambda v: 255 if v < 90 else 0)
    mask = mask.filter(ImageFilter.MinFilter(thickness)).filter(ImageFilter.MaxFilter(thickness))
    return _largest(mask)


def _largest(mask):
    """Keep the biggest connected white shape (drops arrows, flags and leftover specks)."""
    w, h = mask.size
    px = mask.load()
    seen, best = set(), []
    for y in range(h):
        for x in range(w):
            if px[x, y] and (x, y) not in seen:
                comp, q = [], deque([(x, y)])
                seen.add((x, y))
                while q:
                    cx, cy = q.popleft()
                    comp.append((cx, cy))
                    for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if 0 <= nx < w and 0 <= ny < h and px[nx, ny] and (nx, ny) not in seen:
                            seen.add((nx, ny))
                            q.append((nx, ny))
                if len(comp) > len(best):
                    best = comp
    out = Image.new("L", mask.size, 0)
    op = out.load()
    for x, y in best:
        op[x, y] = 255
    return out.crop(out.getbbox())


def _gradient(top, bottom, size):
    g = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / (size - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return g.resize((size, size)).convert("RGBA")


def make(track_map, out, name, time_of_day="night", weather="dry", cars=None, size=SIZE):
    tod, wx = time_of_day.lower(), weather.lower()
    top, bottom, glow = THEMES.get((tod, "rain" if "rain" in wx or "wet" in wx else "dry"), THEMES[("night", "dry")])
    S = size
    img = _gradient(top, bottom, S)
    d = ImageDraw.Draw(img)
    rnd = random.Random(name + tod + wx)
    if "rain" in wx or "wet" in wx:                        # rain streaks
        for _ in range(140):
            x, y, ln = rnd.randrange(-S // 4, S), rnd.randrange(0, S), rnd.randrange(S // 30, S // 12)
            d.line((x, y, x + ln * 0.35, y + ln), fill=(255, 255, 255, rnd.randrange(25, 70)), width=max(1, S // 256))
    elif tod == "night":                                   # stars
        for _ in range(70):
            x, y, r = rnd.randrange(S), rnd.randrange(int(S * 0.55)), rnd.choice((1, 1, 1, 2))
            d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rnd.randrange(60, 200)))
    # diagonal light band for some shine
    band = Image.new("L", (S, S), 0)
    ImageDraw.Draw(band).polygon([(S * 0.55, 0), (S * 0.85, 0), (S * 0.35, S), (S * 0.05, S)], fill=28)
    img.paste((255, 255, 255), (0, 0), band.filter(ImageFilter.GaussianBlur(S // 20)))

    # track: scaled into the upper area, white with a coloured glow
    m = outline(track_map)
    box_w, box_h = S * 0.80, S * 0.52
    k = min(box_w / m.width, box_h / m.height)
    m = m.resize((max(1, int(m.width * k)), max(1, int(m.height * k))), Image.LANCZOS)
    m = m.filter(ImageFilter.MaxFilter(3 if S <= 256 else 5))
    ox, oy = (S - m.width) // 2, int(S * 0.10 + (box_h - m.height) / 2)
    glow_mask = Image.new("L", (S, S), 0)
    glow_mask.paste(m, (ox, oy))
    for r, a in ((S // 18, 0.9), (S // 50, 1.0)):
        g = glow_mask.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(r)).point(lambda v: min(255, int(v * 2.2 * a)))
        img.paste(glow, (0, 0), g)
    img.paste((255, 255, 255), (0, 0), glow_mask)

    # text
    pad = int(S * 0.07)
    title_f = _font(int(S * 0.15))
    while d.textlength(name.upper(), font=title_f) > S - 2 * pad and title_f.size > 20:
        title_f = _font(title_f.size - 4)
    cond = f"{time_of_day.upper()}  ·  {weather.upper()}"
    cond_f = _font(int(S * 0.072), "segoeuib.ttf")
    shade = Image.new("L", (S, S), 0)
    ImageDraw.Draw(shade).rectangle((0, int(S * 0.62), S, S), fill=150)
    img.paste((0, 0, 0), (0, 0), shade.filter(ImageFilter.GaussianBlur(S // 10)))
    d = ImageDraw.Draw(img)
    y = int(S * 0.68)
    d.text((pad, y), name.upper(), font=title_f, fill=(255, 255, 255))
    y += int(title_f.size * 1.12)
    d.text((pad, y), cond, font=cond_f, fill=glow)
    if cars:
        chip_f = _font(int(S * 0.05), "segoeuib.ttf")
        t = f"{cars} CARS"
        tw = d.textlength(t, font=chip_f)
        cx, cy = S - pad - tw - S * 0.04, pad * 0.8
        d.rounded_rectangle((cx, cy, cx + tw + S * 0.04 * 2, cy + chip_f.size * 1.6), radius=S // 40,
                            fill=(0, 0, 0, 110), outline=glow, width=max(1, S // 200))
        d.text((cx + S * 0.04, cy + chip_f.size * 0.25), t, font=chip_f, fill=(255, 255, 255))

    # rounded corners
    corners = Image.new("L", (S, S), 0)
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, S - 1, S - 1), radius=S // 12, fill=255)
    img.putalpha(corners)
    img.save(out)
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    make(a[0], a[1], a[2], a[3] if len(a) > 3 else "night", a[4] if len(a) > 4 else "dry",
         int(a[5]) if len(a) > 5 else None)
    print("saved", a[1])
