"""
scripts/svg_kit.py
------------------
Bộ dựng SVG nhỏ cho các hình trong README: chữ được đổi thành nét vẽ bằng font của trang web,
nên hình hiện giống nhau trên mọi máy và không cần tải gì thêm.

    pip install fonttools brotli
"""

import html
import math
from functools import lru_cache
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

FONTS = Path(__file__).resolve().parents[1] / "web" / "fonts"

# Cùng bảng màu với trang web. Hồng chỉ dành cho đòn tấn công và chỗ bị lộ.
THEMES = {
    "light": {
        "desk": "#eaeff3", "sheet": "#ffffff", "shade": "#d5dee5", "shade2": "#bccad4", "ink": "#0f1a24", "soft": "#4c5c69",
        "rule": "#c3cdd5", "leak": "#f23d70", "leaktext": "#d62358", "leakside": "#d62358", "wash": "#ffd6e1", "pen": "#1f45c4", "penwash": "#dbe3fb",
        "onink": "#ffffff", "ghost": "#93a5b3",
    },
    "dark": {
        "desk": "#141d27", "sheet": "#213040", "shade": "#1a2633", "shade2": "#121b25", "ink": "#eef3f7", "soft": "#a3b4c1",
        "rule": "#3b4b59", "leak": "#ff4f80", "leaktext": "#ff7fa3", "leakside": "#c4285b", "wash": "#53253a", "pen": "#86a3ff", "penwash": "#26345e",
        "onink": "#0f1a24", "ghost": "#6d8191",
    },
}


@lru_cache(None)
def _faces(mono: bool, weight: int, width: int) -> list[TTFont]:
    out = []
    for part in ("latin", "vietnamese", "latin-ext"):
        font = TTFont(FONTS / f"{'plexmono' if mono else 'archivo'}-{part}.woff2")
        out.append(font if mono else instantiateVariableFont(font, {"wght": weight, "wdth": width}))
    return out


@lru_cache(None)
def _glyph(char: str, mono: bool, weight: int, width: int) -> tuple[str, float]:
    for font in _faces(mono, weight, width):
        name = font.getBestCmap().get(ord(char))
        if name:
            glyphs = font.getGlyphSet()
            pen = SVGPathPen(glyphs, ntos=lambda v: str(round(v)))
            glyphs[name].draw(pen)
            return pen.getCommands(), glyphs[name].width
    raise ValueError(f"Font không có ký tự {char!r}")


def measure(text: str, size: float, weight: int = 450, mono: bool = False, width: int = 100) -> float:
    return sum(_glyph(c, mono, weight, width)[1] for c in text) * size / 1000


def wrap(text: str, limit: float, size: float, **style) -> list[str]:
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if measure(longer, size, **style) <= limit or not lines[-1]:
            lines[-1] = longer
        else:
            lines.append(word)
    return lines


class Canvas:
    def __init__(self, width: int, height: int, theme: str, title: str, desc: str):
        self.w, self.h, self.title, self.desc = width, height, title, desc
        self.c = THEMES[theme]
        self.dark = "trắng" if theme == "dark" else "đen"      # tên gọi của màu "ink" trong lời chú thích
        self.body: list[str] = []
        self.glyphs: dict[tuple, str] = {}
        self.css: list[str] = []
        self.rect(0, 0, width, height, self.c["desk"], r=14)

    def color(self, name: str | None) -> str:
        return "none" if name is None else self.c.get(name, name)

    def add(self, markup: str) -> None:
        self.body.append(markup)

    def rect(self, x, y, w, h, fill=None, stroke=None, r=0.0, sw=1.5, dash=None, opacity=None) -> None:
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{max(w, 0):g}" height="{h:g}" fill="{self.color(fill)}"' + self._line(stroke, sw, dash)
                 + (f' rx="{r:g}"' if r else "") + (f' opacity="{opacity}"' if opacity else "") + "/>")

    def _line(self, stroke, sw, dash=None) -> str:
        if not stroke:
            return ""
        return f' stroke="{self.color(stroke)}" stroke-width="{sw:g}"' + (f' stroke-dasharray="{dash}"' if dash else "")

    def path(self, d: str, fill=None, stroke=None, sw=1.5, dash=None, opacity=None, cap="round") -> None:
        self.add(f'<path d="{d}" fill="{self.color(fill)}"{self._line(stroke, sw, dash)} stroke-linecap="{cap}" stroke-linejoin="round"'
                 + (f' opacity="{opacity}"' if opacity else "") + "/>")

    def line(self, x1, y1, x2, y2, stroke="rule", sw=1.5, dash=None) -> None:
        self.path(f"M{x1:g} {y1:g}L{x2:g} {y2:g}", stroke=stroke, sw=sw, dash=dash, cap="butt")

    def circle(self, x, y, r, fill=None, stroke=None, sw=1.5) -> None:
        self.add(f'<circle cx="{x:g}" cy="{y:g}" r="{r:g}" fill="{self.color(fill)}"{self._line(stroke, sw)}/>')

    def polygon(self, points, fill=None, stroke=None, sw=1.5, radius=0.0, opacity=None) -> None:
        """Đa giác, có thể bo góc."""
        n, d = len(points), []
        for i, (x, y) in enumerate(points):
            if not radius:
                d.append(f"{'M' if not i else 'L'}{x:.1f} {y:.1f}")
                continue
            (px, py), (nx, ny) = points[i - 1], points[(i + 1) % n]
            a, b = math.dist((x, y), (px, py)), math.dist((x, y), (nx, ny))
            ra, rb = min(radius, a / 2), min(radius, b / 2)
            sx, sy = x + (px - x) * ra / a, y + (py - y) * ra / a
            ex, ey = x + (nx - x) * rb / b, y + (ny - y) * rb / b
            d.append(f"{'M' if not i else 'L'}{sx:.1f} {sy:.1f}Q{x:.1f} {y:.1f} {ex:.1f} {ey:.1f}")
        self.path("".join(d) + "Z", fill, stroke, sw, opacity=opacity)

    def text(self, x, y, text, size=18, fill="ink", weight=450, anchor="start", mono=False, width=100) -> float:
        """Viết một dòng, trả về bề rộng. y là đường chân chữ."""
        total = measure(text, size, weight, mono, width)
        x -= {"start": 0, "middle": total / 2, "end": total}[anchor]
        uses, at = [], 0.0
        for char in text:
            path, advance = _glyph(char, mono, weight, width)
            if path:
                key = (char, mono, weight, width)
                name = self.glyphs.setdefault(key, f"g{len(self.glyphs)}")
                uses.append(f'<use href="#{name}" x="{at:.0f}"/>')
            at += advance
        s = size / 1000
        self.add(f'<g transform="translate({x:.1f} {y:.1f})scale({s:g} {-s:g})" fill="{self.color(fill)}">{"".join(uses)}</g>')
        return total

    def lines(self, x, y, lines, size=18, gap=1.45, **style) -> float:
        for i, line in enumerate(lines):
            self.text(x, y + i * size * gap, line, size, **style)
        return y + (len(lines) - 1) * size * gap

    def runs(self, x, y, parts, size=18, **style) -> float:
        """Một dòng gồm nhiều đoạn (chữ, ghi đè kiểu)."""
        for text, extra in parts:
            x += self.text(x, y, text, size, **{**style, **extra})
        return x

    def arrow(self, points, stroke="soft", sw=2.0, radius=12.0, head=9.0) -> None:
        """Đường gấp khúc bo góc, có mũi tên ở cuối."""
        (x0, y0), (x1, y1) = points[-2], points[-1]
        length = math.dist((x0, y0), (x1, y1))
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        points = [*points[:-1], (x1 - ux * head * 0.8, y1 - uy * head * 0.8)]
        d = f"M{points[0][0]:.1f} {points[0][1]:.1f}"
        for i in range(1, len(points) - 1):
            (ax, ay), (bx, by), (cx, cy) = points[i - 1], points[i], points[i + 1]
            ra, rb = min(radius, math.dist((ax, ay), (bx, by)) / 2), min(radius, math.dist((bx, by), (cx, cy)) / 2)
            la, lb = math.dist((ax, ay), (bx, by)), math.dist((bx, by), (cx, cy))
            d += f"L{bx + (ax - bx) * ra / la:.1f} {by + (ay - by) * ra / la:.1f}Q{bx:.1f} {by:.1f} {bx + (cx - bx) * rb / lb:.1f} {by + (cy - by) * rb / lb:.1f}"
        self.path(d + f"L{points[-1][0]:.1f} {points[-1][1]:.1f}", stroke=stroke, sw=sw, cap="butt")
        w = head * 0.55
        self.path(f"M{x1:.1f} {y1:.1f}L{x1 - ux * head - uy * w:.1f} {y1 - uy * head + ux * w:.1f}L{x1 - ux * head + uy * w:.1f} {y1 - uy * head - ux * w:.1f}Z", stroke)

    def save(self, path: Path) -> None:
        defs = "".join(f'<path id="{name}" d="{_glyph(*key)[0]}"/>' for key, name in self.glyphs.items())
        style = f"<style>{''.join(self.css)}</style>" if self.css else ""
        path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img">'
            f"<title>{html.escape(self.title)}</title><desc>{html.escape(self.desc)}</desc>{style}<defs>{defs}</defs>"
            + "\n".join(self.body) + "</svg>\n", encoding="utf-8")
