"""Original, neutral Claude Code card glyph (speech bubble, three dots) in the Claude card colour.

Usage: py -3.13 -I brand/make_assistant_icon.py OUT.png PREVIEW.png
Written for Checkpointer; it does not reproduce any provider logo.
"""
import math, struct, zlib, sys
COL = (237, 170, 132)
N, SS = 15, 8
def rrect_sdf(x, y, x0, y0, x1, y1, r):
    cx, cy = (x0+x1)/2, (y0+y1)/2; hx, hy = (x1-x0)/2-r, (y1-y0)/2-r
    qx, qy = abs(x-cx)-hx, abs(y-cy)-hy
    return math.hypot(max(qx,0), max(qy,0)) + min(max(qx,qy),0) - r
def seg(px, py, ax, ay, bx, by):
    dx, dy = bx-ax, by-ay; t = max(0, min(1, ((px-ax)*dx+(py-ay)*dy)/(dx*dx+dy*dy)))
    return math.hypot(px-ax-t*dx, py-ay-t*dy)
def cover(x, y):
    w = 0.62  # half stroke width, like the other line icons
    d = abs(rrect_sdf(x, y, 1.9, 2.4, 13.1, 10.6, 3.0))
    inside_gap = 4.2 < x < 6.6 and y > 10.0  # opening for the tail
    ink = d < w and not inside_gap
    ink = ink or seg(x, y, 4.3, 10.6, 3.7, 13.2) < w or seg(x, y, 3.7, 13.2, 6.6, 10.6) < w
    ink = ink or any(math.hypot(x-cx, y-6.5) < 0.78 for cx in (4.5, 7.5, 10.5))
    return ink
def render():
    rows = []
    for j in range(N):
        row = bytearray()
        for i in range(N):
            a = sum(cover(i+(u+.5)/SS, j+(v+.5)/SS) for u in range(SS) for v in range(SS)) / SS**2
            row += bytes(COL) + bytes([round(a*255)])
        rows.append(row)
    return rows
def png(rows, w, h):
    raw = b"".join(b"\0"+bytes(r) for r in rows)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t+d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
rows = render()
open(sys.argv[1], "wb").write(png(rows, N, N))
# 16x preview on dark glass background
Z = 16; big = []
for j in range(N*Z):
    r = bytearray()
    for i in range(N*Z):
        a = rows[j//Z][(i//Z)*4+3]/255; bg = (20, 26, 34)
        r += bytes(round(bg[k]*(1-a)+COL[k]*a) for k in range(3)) + b"\xff"
    big.append(r)
open(sys.argv[2], "wb").write(png(big, N*Z, N*Z))
print("\n".join("".join(" .:-=+*#%@"[min(9, r[i*4+3]*10//256)] for i in range(N)) for r in rows))
