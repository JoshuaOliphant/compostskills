# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools", "brotli", "resvg-py", "uharfbuzz"]
# ///
"""Draw the compostskills artwork: the repo cover and the pressed frond on the website.

Run `uv run scripts/cover.py`. It writes `website/assets/cover.png` (the README banner, GitHub's
social preview and the website's share image are all this one file) and
`website/assets/specimen.svg` (the frond the website mounts on its sheet). The drawing is seeded,
so the same script gives the same leaves every time.

The frond is the site's mark grown up. Each leaflet stands for a section of a skill: olive ones
came with it, violet ones are yours, and one that is half of each is a section you edited.
"""

import io
import math
import random
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import resvg_py
import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ASSETS = Path(__file__).resolve().parent.parent / "website" / "assets"
FONT = ASSETS / "fonts" / "bricolage-grotesque-text.woff2"

# The same names and values as :root in website/styles.css.
CABINET, BOARD, SLIP, HAIR = "#e6e8e0", "#f6f6f1", "#fbfbf7", "#c9ccbf"
INK, INK_SOFT = "#1d261d", "#4d5749"
FROND, FROND_DEEP, STAMP, STAMP_DEEP = "#5d7343", "#3a4f30", "#5b3f87", "#452f69"
TAPE = "#ded6ba"

Point = tuple[float, float]


def mix(a: str, b: str, amount: float) -> str:
    """The color `amount` of the way from `a` to `b`."""
    pairs = zip(bytes.fromhex(a[1:]), bytes.fromhex(b[1:]), strict=True)
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in pairs)


def bezier(p: list[Point], t: float) -> Point:
    """The point at `t` on the cubic curve `p`."""
    u = 1 - t
    w = (u**3, 3 * u * u * t, 3 * u * t * t, t**3)
    return (
        sum(k * q[0] for k, q in zip(w, p, strict=True)),
        sum(k * q[1] for k, q in zip(w, p, strict=True)),
    )


def path(points: list[Point], close: bool = True) -> str:
    """An SVG path through `points`, in straight pieces short enough to read as curves."""
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points) + ("Z" if close else "")


@dataclass
class Frond:
    """A sword fern frond: one stalk, single leaflets down each side, each with a small thumb."""

    stalk: list[Point]
    reach: float  # the longest leaflet
    pairs: int
    mine: frozenset[tuple[int, int]]  # (pair, side) of the violet leaflets
    edited: frozenset[tuple[int, int]] = frozenset()  # of the half-violet ones
    seed: int = 7
    steps: int = 44  # points along a leaflet; fewer make a smaller file

    def leaflet(self, base: Point, angle: float, length: float, side: int) -> tuple[str, str, str]:
        """The outline, shaded lower half and midrib of a leaflet leaving `base` at `angle`."""
        curl = -side * 0.34  # tips bend toward the top of the frond, as on the mark
        half = length * 0.068 + 1.4
        spine, upper, lower = [], [], []
        steps = self.steps
        x, y = base
        for i in range(steps + 1):
            s = i / steps
            a = angle + curl * s * s
            spine.append((x, y))
            width = half * min(1.0, (s / 0.06) ** 0.6) * (1 - s**2.6) ** 0.9 * (1 - 0.34 * s)
            tooth = 1 + 0.13 * ((s * 15) % 1) * (0.12 < s < 0.96)
            thumb = 1.05 * half * math.exp(-(((s - 0.085) / 0.045) ** 2))
            nx, ny = math.sin(a) * side, -math.cos(a) * side
            up, down = width * tooth + thumb, width * tooth
            upper.append((x + nx * up, y + ny * up))
            lower.append((x - nx * down, y - ny * down))
            x += math.cos(a) * length / steps
            y += math.sin(a) * length / steps
        return (
            path(upper + lower[::-1]),
            path(spine + lower[::-1]),
            path(spine[: int(steps * 0.93)], close=False),
        )

    def svg(self) -> str:
        """The frond, drawn from the base up so later leaflets lie over earlier ones."""
        rng = random.Random(self.seed)
        stroke = max(1.6, self.reach * 0.03)
        out = []
        for i in range(self.pairs):
            for side in (-1, 1):
                t = 0.13 + 0.845 * ((i + (0.42 if side > 0 else 0)) / self.pairs) ** 0.94
                (x0, y0), (x1, y1) = bezier(self.stalk, t - 0.01), bezier(self.stalk, t + 0.01)
                heading = math.atan2(y1 - y0, x1 - x0)
                grown = min(1.0, 0.5 + 2.1 * (t - 0.13)) * (1 - ((t - 0.13) / 0.87) ** 2.3) ** 0.86
                length = self.reach * max(grown, 0.05) * rng.uniform(0.95, 1.04)
                spread = math.radians(84 - 40 * t**1.7) + rng.uniform(-0.05, 0.05)
                body, shade, rib = self.leaflet(
                    bezier(self.stalk, t), heading + side * spread, length, side
                )
                if (i, side) in self.mine:
                    color, dark = STAMP, STAMP_DEEP
                    light = mix(STAMP, BOARD, 0.45)
                else:
                    color = mix(FROND, rng.choice(["#8a8f52", FROND_DEEP]), rng.uniform(0.0, 0.3))
                    dark = mix(color, FROND_DEEP, 0.5)
                    light = mix(color, BOARD, 0.42)
                if (i, side) in self.edited:
                    dark, depth = STAMP, 1.0
                else:
                    depth = 0.5
                out.append(
                    f'<path d="{body}" fill="{color}"/>'
                    f'<path d="{shade}" fill="{dark}" opacity="{depth:g}"/>'
                    f'<path d="{rib}" fill="none" stroke="{light}"'
                    f' stroke-width="{stroke * 0.3:.2f}"/>'
                )
        line = [bezier(self.stalk, k / 60) for k in range(61)]
        left, right = [], []
        for k, (x, y) in enumerate(line):
            (ax, ay), (bx, by) = line[max(k - 1, 0)], line[min(k + 1, 60)]
            n = math.hypot(bx - ax, by - ay)
            w = stroke * (1 - 0.82 * k / 60) * 0.72
            left.append((x - (by - ay) / n * w, y + (bx - ax) / n * w))
            right.append((x + (by - ay) / n * w, y - (bx - ax) / n * w))
        out.append(
            f'<path d="{path(left + right[::-1])}" fill="{mix(FROND_DEEP, "#6b5a34", 0.45)}"/>'
        )
        return "".join(out)


@cache
def font(weight: int) -> tuple[TTFont, hb.Font]:
    """The website's own font at one weight, to draw with and to space with."""
    face = instantiateVariableFont(TTFont(FONT), {"wght": weight})
    face.flavor = None
    data = io.BytesIO()
    face.save(data)
    return face, hb.Font(hb.Face(data.getvalue()))


def text(
    x: float,
    y: float,
    size: float,
    words: str,
    *,
    weight: int = 400,
    fill: str = INK,
    tracking: float = 0.0,
    end: bool = False,
) -> str:
    """`words` as outlines starting (or, with `end`, finishing) at `x`: no font to install."""
    face, shaper = font(weight)
    glyphs, order, scale = face.getGlyphSet(), face.getGlyphOrder(), size / shaper.face.upem
    line = hb.Buffer()
    line.add_str(words)
    line.guess_segment_properties()
    hb.shape(shaper, line)
    steps = [p.x_advance * scale + tracking * size for p in line.glyph_positions]
    if end:
        x -= sum(steps) - tracking * size
    pen = SVGPathPen(glyphs, ntos=lambda v: f"{v:.2f}")
    for glyph, step in zip(line.glyph_infos, steps, strict=True):
        glyphs[order[glyph.codepoint]].draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
        x += step
    return f'<path d="{pen.getCommands()}" fill="{fill}"/>'


def rect(x: float, y: float, w: float, h: float, fill: str, extra: str = "") -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" {extra}/>'


def tape(x: float, y: float, w: float, h: float, turn: float) -> str:
    """A strip of gummed linen centered on `x`, `y`."""
    threads = "".join(
        f'<path d="M{-w / 2} {-h / 2 + k * h / 7:.1f}H{w / 2}" stroke="#fff" opacity=".22"/>'
        for k in range(1, 7)
    )
    strip = rect(-w / 2, -h / 2, w, h, TAPE, 'opacity=".86"')
    return (
        f'<g transform="translate({x} {y}) rotate({turn})" filter="url(#lift-s)">'
        f"{strip}{threads}</g>"
    )


def mark(x: float, y: float, height: float) -> str:
    """The site's own frond mark, read from the file the site uses."""
    svg = (ASSETS / "frond.svg").read_text()
    inner = svg[svg.index(">") + 1 : svg.rindex("</svg>")]
    return f'<g transform="translate({x} {y}) scale({height / 64})">{inner}</g>'


def label(x: float, y: float) -> str:
    """The collection label: the same four facts as the one on the website."""
    facts = [
        ("Source", "writing-skills"),
        ("Skill", "review"),
        ("Version", "3f9a1c07b2e4"),
        ("License", "MIT"),
    ]
    out = [rect(0, 0, 236, 134, SLIP, f'stroke="{INK_SOFT}" stroke-width="1.2"')]
    for k, (name, value) in enumerate(facts):
        base = 28 + k * 31
        out.append(text(14, base, 15.5, name, fill=INK_SOFT))
        out.append(text(222, base, 15.5, value, weight=600, end=True))
        if k:
            out.append(rect(14, base - 20.5, 208, 1, HAIR))
    return f'<g transform="translate({x} {y})" filter="url(#lift-s)">{"".join(out)}</g>'


def slip(x: float, y: float) -> str:
    """A determination slip: what changed upstream, and the ruling stamped on it."""
    stamp = text(0, 0, 25, "ADAPT", weight=700, fill=STAMP, tracking=0.12)
    return (
        f'<g transform="translate({x} {y}) rotate(-2.2)" filter="url(#lift)">'
        + rect(0, 0, 268, 124, SLIP, f'stroke="{HAIR}"')
        + text(20, 37, 21, "Review > Steps", weight=700, tracking=-0.01)
        + text(20, 63, 17, "changed upstream", fill=INK_SOFT)
        + '<g transform="translate(143 105) rotate(-8)" opacity=".9">'
        + f'<rect x="-11" y="-24" width="122" height="35" rx="5" fill="none" stroke="{STAMP}"'
        + ' stroke-width="2.6"/>'
        + stamp
        + "</g></g>"
    )


DEFS = """<defs>
<filter id="lift" color-interpolation-filters="sRGB" x="-20%" y="-20%" width="140%" height="150%">
<feDropShadow dx="0" dy="9" stdDeviation="9" flood-color="#1d261d" flood-opacity=".24"/></filter>
<filter id="lift-s" color-interpolation-filters="sRGB" x="-20%" y="-30%" width="140%" height="170%">
<feDropShadow dx="0" dy="1.5" stdDeviation="1.6" flood-color="#1d261d" flood-opacity=".2"/></filter>
<filter id="press" color-interpolation-filters="sRGB" x="-10%" y="-10%" width="120%" height="120%">
<feDropShadow dx="1.5" dy="3" stdDeviation="2.4" flood-color="#1d261d" flood-opacity=".26"/>
</filter>
<filter id="sheet" color-interpolation-filters="sRGB" x="-20%" y="-20%" width="140%" height="140%">
<feDropShadow dx="0" dy="18" stdDeviation="22" flood-color="#1d261d" flood-opacity=".2"/></filter>
</defs>"""


def cover() -> str:
    """1280 by 640: the size GitHub asks for, with nothing that matters in the outer 40."""
    fern = Frond(
        stalk=[(968, 716), (978, 500), (880, 262), (1006, 36)],
        reach=190,
        pairs=21,
        mine=frozenset({(6, -1), (7, -1), (11, 1)}),
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 640">'
        + DEFS
        + rect(0, 0, 1280, 640, CABINET)
        + f'<g filter="url(#sheet)">{rect(736, -40, 620, 720, BOARD)}</g>'
        + f'<g filter="url(#press)">{fern.svg()}</g>'
        + tape(960, 607, 74, 23, -5)
        + tape(953, 182, 56, 17, 12)
        + slip(556, 466)
        + label(1004, 466)
        + mark(66, 176, 110)
        + text(142, 267, 84, "compostskills", weight=700, tracking=-0.035)
        + text(70, 350, 32, "Make your own version of any agent skill.", tracking=-0.012)
        + text(70, 394, 32, "Still see what changed upstream.", tracking=-0.012, fill=INK_SOFT)
        + "</svg>"
    )


def specimen() -> str:
    """The same plant on its own, upright, for the website to mount.

    The skill mounted beside it has one section its owner edited and one they wrote.
    """
    fern = Frond(
        stalk=[(190, 716), (172, 500), (120, 260), (214, 16)],
        reach=168,
        pairs=21,
        mine=frozenset({(11, 1)}),
        edited=frozenset({(7, -1)}),
        steps=30,
    )
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 720">{fern.svg()}</svg>\n'


if __name__ == "__main__":
    (ASSETS / "specimen.svg").write_text(specimen())
    (ASSETS / "cover.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=cover(), zoom=2)))
