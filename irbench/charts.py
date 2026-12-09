"""Charts on Tk canvases: the score gauge, the league spread, and line charts of fps and load over a run.
Each redraws itself when its canvas is resized. Tk draws lines and arcs without anti-aliasing, which looks
jagged, so the curves are drawn with Pillow at 4x and scaled down into the canvas; text and the straight
grid lines stay Tk's own, which are already sharp."""
import math
import statistics
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

SS = 4      # supersampling for the anti-aliased layer

GRID = "#232836"
AXIS = "#5d6578"
LABEL_FONT = ("Segoe UI", -11)


def smooth(vals, k):
    """Centred moving average over k bins, skipping gaps."""
    if k <= 1:
        return list(vals)
    h = k // 2
    out = []
    for i in range(len(vals)):
        w = [v for v in vals[max(0, i - h): i + h + 1] if v is not None]
        out.append(statistics.mean(w) if w else None)
    return out


def nice_max(v, step=10):
    return max(step, math.ceil(v / step) * step)


class Canvas(tk.Canvas):
    """A canvas that calls draw() whenever its size changes or new data arrives."""

    def __init__(self, master, bg, height, **kw):
        super().__init__(master, bg=bg, height=height, highlightthickness=0, bd=0, **kw)
        self.bg = bg
        self.bind("<Configure>", lambda e: self.after_idle(self.redraw))

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w > 20 and h > 20:
            self.draw(w, h)

    def smooth_layer(self, w, h):
        """A transparent picture at SS times the canvas size to draw curves on; finish with show_layer()."""
        self._layer = Image.new("RGBA", (int(w * SS), int(h * SS)), (0, 0, 0, 0))
        return ImageDraw.Draw(self._layer)

    def show_layer(self):
        img = self._layer.resize((self._layer.width // SS, self._layer.height // SS), Image.LANCZOS)
        self._photo = ImageTk.PhotoImage(img)          # keep a reference or Tk drops the picture
        self.create_image(0, 0, image=self._photo, anchor="nw")


def _pts(pts):
    return [(x * SS, y * SS) for x, y in pts]


def _line(d, pts, color, width):
    """A round-jointed, round-capped polyline on the supersampled layer."""
    if len(pts) < 2:
        return
    wd = max(1, round(width * SS))
    p = _pts(pts)
    d.line(p, fill=color, width=wd, joint="curve")
    r = wd / 2
    for x, y in (p[0], p[-1]):
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)

    def draw(self, w, h):
        pass


class Gauge(Canvas):
    """A 240° arc filled to the score, with the number in the middle."""

    def __init__(self, master, bg, size, track, color, text_color, sub_color, scale=1.0):
        super().__init__(master, bg, size, width=size)
        self.track, self.color, self.text_color, self.sub_color, self.s = track, color, text_color, sub_color, scale
        self.value, self.top, self.label = None, 60, "AVG FPS"

    def set(self, value, top=None, color=None):
        self.value = value
        self.top = top or nice_max((value or 0) * 1.3, 10)
        if color:
            self.color = color
        self.redraw()

    def draw(self, w, h):
        s = self.s
        pad = 16 * s
        r = min(w, h * 1.15) / 2 - pad
        cx, cy = w / 2, r + pad + 4 * s
        box = (cx - r, cy - r, cx + r, cy + r)
        width = 18 * s
        # Pillow's angles run clockwise from 3 o'clock: the 240° arc goes from 150° round to 390°
        d = self.smooth_layer(w, h)
        hw = width / 2                                    # Pillow puts the stroke inside the box; Tk centres it
        big = [v * SS for v in (box[0] - hw, box[1] - hw, box[2] + hw, box[3] + hw)]
        d.arc(big, 150, 390, fill=self.track, width=round(width * SS))
        if self.value:
            frac = max(0.0, min(1.0, self.value / self.top))
            if frac > 0:
                d.arc(big, 150, 150 + 240 * frac, fill=self.color, width=round(width * SS))
            a = math.radians(210 - 240 * frac)
            x, y = cx + r * math.cos(a), cy - r * math.sin(a)
            k = 13 * s
            d.ellipse([v * SS for v in (x - k, y - k, x + k, y + k)], fill=self.bg, outline=self.color,
                      width=round(4 * s * SS))
        self.show_layer()
        self.create_text(cx, cy - 4 * s, text=f"{self.value:.1f}" if self.value else "–", fill=self.text_color,
                         font=("Segoe UI", -int(54 * s), "bold"))
        self.create_text(cx, cy + 38 * s, text=self.label, fill=self.sub_color, font=("Segoe UI", -int(11 * s), "bold"))


class Spread(Canvas):
    """The league's spread of results on this test (a smoothed histogram), with your score and the average."""

    def __init__(self, master, bg, height, fill, line, you_color, avg_color, scale=1.0):
        super().__init__(master, bg, height)
        self.fill, self.line, self.you_color, self.avg_color, self.s = fill, line, you_color, avg_color, scale
        self.values, self.you = [], None

    def set(self, values, you):
        self.values, self.you = [v for v in values if v], you
        self.redraw()

    def draw(self, w, h):
        s = self.s
        base = h - 18 * s
        vals = self.values
        if len(vals) < 2:
            self.create_text(w / 2, h / 2, text="League spread appears once a few people\nhave run this test.",
                             fill=AXIS, font=LABEL_FONT, justify="center")
            return
        lo = max(0, math.floor((min(vals + [self.you or vals[0]]) * 0.8) / 10) * 10)
        hi = math.ceil((max(vals + [self.you or vals[0]]) * 1.15) / 10) * 10
        sd = statistics.pstdev(vals) or 1
        bw = max(1.5, 1.06 * sd * len(vals) ** -0.2)
        xs = [lo + (hi - lo) * i / 80 for i in range(81)]
        ys = [sum(math.exp(-0.5 * ((x - v) / bw) ** 2) for v in vals) for x in xs]
        top = max(ys) or 1
        px = lambda x: (x - lo) / (hi - lo) * w
        py = lambda y: base - y / top * (base - 6 * s)
        pts = [(px(x), py(y)) for x, y in zip(xs, ys)]
        d = self.smooth_layer(w, h)
        d.polygon(_pts([(0, base)] + pts + [(w, base)]), fill=self.fill)
        _line(d, pts, self.line, 2 * s)
        self.show_layer()
        self.create_line(0, base, w, base, fill=GRID)
        step = 10 if hi - lo <= 60 else 20
        for t in range(int(lo), int(hi) + 1, step):
            self.create_text(px(t), base + 9 * s, text=str(t), fill=AXIS, font=LABEL_FONT)
        avg = statistics.mean(vals)
        self.create_line(px(avg), 4 * s, px(avg), base, fill=self.avg_color, dash=(3, 3), width=1.5 * s)
        if self.you:
            self.create_line(px(self.you), 2 * s, px(self.you), base, fill=self.you_color, width=2.5 * s)


class Lines(Canvas):
    """Line chart over a run: several series, a y axis, an optional target line and lap marks."""

    def __init__(self, master, bg, height, scale=1.0, unit="", y_max=None, target=None):
        super().__init__(master, bg, height)
        self.s, self.unit, self.y_max, self.target = scale, unit, y_max, target
        self.series, self.dt, self.laps, self.x_labels, self.lap_label = [], 0.5, [], True, True

    def set(self, series, dt=0.5, laps=None, target=None):
        """series: [(values, color, width)]."""
        self.series, self.dt, self.laps = series, dt, laps or []
        if target is not None:
            self.target = target
        self.redraw()

    def draw(self, w, h):
        s = self.s
        left, right, top, bottom = 40 * s, 10 * s, 8 * s, (22 if self.x_labels else 8) * s
        pw, ph = w - left - right, h - top - bottom
        vals = [v for vs, _c, _w in self.series for v in vs if v is not None]
        if not vals:
            self.create_text(w / 2, h / 2, text="No runs to show here yet.", fill=AXIS, font=LABEL_FONT)
            return
        n = max(len(vs) for vs, _c, _w in self.series)
        if self.y_max:
            y0, y1 = 0, self.y_max
        else:
            step = 10 if max(vals) - min(vals) < 80 else 20
            y0 = max(0, math.floor(min(vals) * 0.85 / step) * step)
            y1 = math.ceil(max(vals) * 1.08 / step) * step
            if y1 - y0 < 2 * step:
                y1 = y0 + 2 * step
        px = lambda i: left + i / max(1, n - 1) * pw
        py = lambda v: top + (1 - (v - y0) / (y1 - y0)) * ph
        ticks = 4
        for k in range(ticks + 1):
            v = y0 + (y1 - y0) * k / ticks
            y = py(v)
            self.create_line(left, y, w - right, y, fill=GRID)
            self.create_text(left - 8 * s, y, text=f"{v:.0f}", fill=AXIS, font=LABEL_FONT, anchor="e")
        for i in self.laps:
            x = px(i)
            self.create_line(x, top, x, top + ph, fill=AXIS, dash=(2, 4))
            if self.lap_label:
                self.create_text(x + 4 * s, top + 8 * s, text="Start/finish", fill=AXIS, font=LABEL_FONT, anchor="w")
        if self.target and y0 < self.target < y1:
            y = py(self.target)
            self.create_line(left, y, w - right, y, fill=AXIS, dash=(5, 4))
        if self.x_labels:
            secs = n * self.dt
            for k in range(5):
                t = secs * k / 4
                self.create_text(px(k / 4 * (n - 1)), h - 9 * s, text=f"{t:.0f}s", fill=AXIS, font=LABEL_FONT)
        d = self.smooth_layer(w, h)
        for vs, color, width in self.series:
            seg = []
            for i, v in enumerate(vs):
                if v is None:
                    _line(d, seg, color, width * s)
                    seg = []
                else:
                    seg.append((px(i), py(min(max(v, y0), y1))))
            _line(d, seg, color, width * s)
        self.show_layer()


def lap_marks(pos):
    """Bins where the car crosses the start/finish line (track position wraps from ~1 to ~0)."""
    out, last = [], None
    for i, p in enumerate(pos or []):
        if p is not None and last is not None and last > 0.8 and p < 0.2:
            out.append(i)
        last = p if p is not None else last
    return out
