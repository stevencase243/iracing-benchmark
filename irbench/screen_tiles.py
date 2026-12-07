"""The screen test picker: a grid of tiles, each with a small picture of the screen shape (one monitor,
ultrawide, super ultrawide, triples or a VR headset), the same pictures as on the leaderboard page."""
import math
import re
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw

S = 8                      # draw at 8x the 34x22 picture, then shrink: smooth lines


def _quad(p0, c, p1, n=24):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in (i / n for i in range(n + 1))]


def _arc(cx, cy, r, a0, a1, n=10):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def _rrect(x, y, w, h, r):
    return (_arc(x + r, y + r, r, 180, 270) + _arc(x + w - r, y + r, r, 270, 360) +
            _arc(x + w - r, y + h - r, r, 0, 90) + _arc(x + r, y + h - r, r, 90, 180))


STAND = [[(17, 13.5), (17, 17)], [(12.5, 18), (21.5, 18)]]


def shapes(kind):
    """Closed outlines and open lines of one picture, in the 34x22 frame."""
    if kind == "vr":
        body = (_arc(8, 7, 3, 180, 270) + _arc(26, 7, 3, 270, 360) + _arc(26, 13, 3, 0, 90) +
                [(19.5, 16), (17, 13), (14.5, 16)] + _arc(8, 13, 3, 90, 180))
        return [body], [[(5, 9), (3, 9)], [(29, 9), (31, 9)]]
    if kind == "triples":
        return ([_rrect(11, 3.5, 12, 8, 1), [(2.5, 5.5), (9, 3.5), (9, 11.5), (2.5, 10)],
                 [(31.5, 5.5), (25, 3.5), (25, 11.5), (31.5, 10)]], STAND)
    if kind == "super":
        return [_quad((1.5, 5), (17, 2.4), (32.5, 5)) + _quad((32.5, 11), (17, 8.4), (1.5, 11))], STAND
    if kind == "ultrawide":
        return [_quad((5, 4.5), (17, 2.5), (29, 4.5)) + _quad((29, 12.5), (17, 10.5), (5, 12.5))], STAND
    return [_rrect(9, 3, 16, 10, 1.2)], STAND


def icon(kind, color, width=40):
    img = Image.new("RGBA", (34 * S, 22 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lw = round(1.6 * S)
    for outline in shapes(kind)[0]:
        pts = [(x * S, y * S) for x, y in outline]
        d.line(pts + pts[:2], fill=color, width=lw, joint="curve")
    for line in shapes(kind)[1]:
        pts = [(x * S, y * S) for x, y in line]
        d.line(pts, fill=color, width=lw)
        for x, y in (pts[0], pts[-1]):                     # round ends
            d.ellipse((x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2), fill=color)
    h = round(width * 22 / 34)
    return ctk.CTkImage(img.resize((width * 2, h * 2), Image.LANCZOS), size=(width, h))


def kind_of(key, own_short=""):
    """Picture for a screen test key (1080p, 1440p-21x9, triples-1440p, mine, vr...)."""
    if key == "vr":
        return "vr"
    if key.startswith("triples"):
        return "triples"
    if key == "1440p-32x9":
        return "super"
    if key == "1440p-21x9":
        return "ultrawide"
    if key == "mine":
        m = re.match(r"(\d+)x(\d+)(?:, (\d+) screens)?", own_short or "")
        if m:
            w, h, n = int(m[1]), int(m[2]), int(m[3] or 1)
            if n >= 3:
                return "triples"
            a = w / n / h
            return "super" if a >= 3 else "ultrawide" if a >= 2.1 else "single"
    return "single"


def short_label(label):
    if label.startswith("My own screens"):
        return "My screens"
    return label.replace("Standard ", "")


class ScreenTiles(tk.Frame):
    """Works like the dropdown it replaces: get(), set(label), configure(values=[labels]), command(label)."""

    def __init__(self, master, modes, own_short, colors, command, fits=lambda key: True, columns=4):
        self.c = colors
        super().__init__(master, bg=colors["card"])
        self.command, self.fits, self.columns = command, fits, columns
        self.modes, self.own_short, self.value, self.tiles, self.icons = dict(modes), own_short, None, {}, {}
        self.build()

    def _icon(self, kind, color):
        if (kind, color) not in self.icons:
            self.icons[kind, color] = icon(kind, color)
        return self.icons[kind, color]

    def build(self):
        for w in self.winfo_children():
            w.destroy()
        self.tiles = {}
        for i, (label, key) in enumerate(self.modes.items()):
            t = ctk.CTkFrame(self, fg_color=self.c["tile"], corner_radius=10, border_width=2,
                             border_color=self.c["tile"], height=58)
            t.grid(row=i // self.columns, column=i % self.columns, sticky="nsew", padx=3, pady=3)
            t.grid_propagate(False)
            t.pack_propagate(False)
            pic = ctk.CTkLabel(t, text="", height=26)
            pic.pack(pady=(4, 0))
            name = tk.Label(t, text=short_label(label), font=self.c["font"], fg=self.c["text"], bg=self.c["tile"],
                            wraplength=88, justify="center")
            name.pack(pady=(1, 0))
            for w in (t, pic, name):
                w.bind("<Button-1>", lambda e, lb=label: self.pick(lb))
                w.configure(cursor="hand2")
            self.tiles[label] = (t, pic, name, key)
        for c in range(self.columns):
            self.grid_columnconfigure(c, weight=1, uniform="tile")
        self.paint()

    def paint(self):
        for label, (t, pic, name, key) in self.tiles.items():
            on = label == self.value
            ok = self.fits(key)
            bg = self.c["on_bg"] if on else self.c["tile"]
            fg = self.c["accent"] if on else (self.c["muted"] if ok else self.c["dim"])
            t.configure(fg_color=bg, border_color=self.c["accent"] if on else self.c["tile"])
            pic.configure(image=self._icon(kind_of(key, self.own_short), fg), fg_color=bg)
            name.configure(bg=bg, fg=self.c["text"] if on or ok else self.c["dim"])

    def pick(self, label):
        if self.cget("cursor") == "watch":
            return
        self.set(label)
        self.command(label)

    def get(self):
        return self.value

    def set(self, label):
        self.value = label
        self.paint()

    def configure(self, cnf=None, **kw):
        if "values" in kw:
            labels = kw.pop("values")
            self.modes = {lb: self.master_modes().get(lb, "") for lb in labels}
            self.build()
        if kw or cnf:
            return super().configure(cnf, **kw)

    def master_modes(self):
        return self.modes_source() if callable(getattr(self, "modes_source", None)) else self.modes
