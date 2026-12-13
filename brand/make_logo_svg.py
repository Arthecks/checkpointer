"""Write the approved Checkpointer knot as SVG from the same geometry as the raster master.

Usage: python make_logo_svg.py OUTPUT.svg
Geometry and colours match design/logo-v1/render_logo.py (minimal variant):
trefoil ribbon width 1.05, gap ribbon width 1.05 * 1.62, ribbon height 0.6 * z,
periodic smoothstep gradient mint -> teal -> blue-petrol, as rendered. Pure standard library.
At every crossing the upper strand has z > 0 and the lower z < 0, so one mask
of the upper strand's gap ribbon reproduces the raster holdout exactly.
"""
import math
import sys

ALONG = 1200
WIDTH = 1.05
GAP = WIDTH * 1.62
STOPS = [(0.373, 0.890, 0.753), (0.20, 0.74, 0.72), (0.15, 0.58, 0.70)]
SCALE = 100.0  # SVG units per model unit


def palette(s):
    n = len(STOPS)
    x = (s * n) % n
    i = int(x)
    t = x - i
    t = t * t * (3 - 2 * t)
    a, b = STOPS[i], STOPS[(i + 1) % n]
    c = [p + (q - p) * t for p, q in zip(a, b)]
    # Blender 2.91 stores vertex colours as sRGB bytes, so the approved raster shows
    # the linearised stop values directly. Reproduce that appearance exactly.
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return "#%02x%02x%02x" % tuple(round(255 * x) for x in c)


def knot(i):
    t = 2 * math.pi * i / ALONG
    return (math.sin(t) + 2 * math.sin(2 * t), math.cos(t) - 2 * math.cos(2 * t), -0.6 * math.sin(3 * t))


pts = [knot(i) for i in range(ALONG)]


def side(i, width):
    a, b = pts[(i + 1) % ALONG], pts[i - 1]
    dx, dy = a[0] - b[0], a[1] - b[1]
    length = math.hypot(dx, dy)
    return -dy / length * width / 2, dx / length * width / 2


def edge(i, width, sign):
    sx, sy = side(i % ALONG, width)
    p = pts[i % ALONG]
    # The raster camera looks down -Z with -Y up and -X right (a half turn).
    return -(p[0] + sign * sx) * SCALE, (p[1] + sign * sy) * SCALE


def quad(i, width, span):
    ring = [edge(i + k, width, 1) for k in range(span + 1)]
    ring += [edge(i + k, width, -1) for k in reversed(range(span + 1))]
    return "M" + "L".join("%.2f %.2f" % xy for xy in ring) + "Z"


def main(out):
    xs, ys = [], []
    for i in range(ALONG):
        for sign in (1, -1):
            x, y = edge(i, WIDTH, sign)
            xs.append(x)
            ys.append(y)
    pad = 0.04 * max(max(xs) - min(xs), max(ys) - min(ys))
    x0, y0 = min(xs) - pad, min(ys) - pad
    w, h = max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad
    side_len = max(w, h)
    x0 -= (side_len - w) / 2
    y0 -= (side_len - h) / 2

    low = [i for i in range(ALONG) if pts[i][2] < 0]
    high = [i for i in range(ALONG) if pts[i][2] >= 0]
    # Each colour quad spans two steps so neighbours overlap; no anti-aliasing seams.
    def band(indices):
        return "".join('<path fill="%s" d="%s"/>' % (palette((i + 1) / ALONG), quad(i, WIDTH, 2)) for i in indices)

    cut = "".join(quad(i, GAP, 1) for i in high)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="%.2f %.2f %.2f %.2f" width="1024" height="1024">'
        "<title>Checkpointer</title>"
        '<mask id="gap" maskUnits="userSpaceOnUse" x="%.2f" y="%.2f" width="%.2f" height="%.2f">'
        '<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="#fff"/><path fill="#000" d="%s"/></mask>'
        '<g mask="url(#gap)">%s</g><g>%s</g></svg>\n'
    ) % (x0, y0, side_len, side_len, x0, y0, side_len, side_len, x0, y0, side_len, side_len,
         cut, band(low), band(high))
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(svg)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "checkpointer-logo.svg")
