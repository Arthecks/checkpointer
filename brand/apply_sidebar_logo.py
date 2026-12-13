"""Replace the old layered mark in the sidebar shell with the approved knot logo.

Usage: blender -b --factory-startup -P apply_sidebar_logo.py -- SHELL.png LOGO_MASTER.png
Only the mark area changes: its background is rebuilt per row from the pixels on both
sides, then the knot is composited at the old mark's centre. The wordmark stays.
"""
import sys

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
SHELL, LOGO = args[0], args[1]
X0, X1, Y0, Y1 = 26, 55, 31, 65      # old mark bounds in the 1080 x 675 shell
CX, CY, SIZE = 39.5, 48.0, 30          # knot centre and box size in pixels


def load(path):
    img = bpy.data.images.load(path)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    return img, np.array(img.pixels[:], np.float32).reshape(h, w, 4)[::-1].copy()


def crop(px):
    ys, xs = np.nonzero(px[..., 3] > 0.01)
    half = max(ys.max() - ys.min(), xs.max() - xs.min()) / 2 + 1
    cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
    y0, x0 = int(cy - half), int(cx - half)
    n = int(2 * half)
    return px[y0:y0 + n, x0:x0 + n]


def resize(px, size):
    pre = px.copy()
    pre[..., :3] *= pre[..., 3:4]
    e = np.linspace(0, px.shape[0], size + 1).astype(int)
    out = np.array([[pre[e[i]:e[i + 1], e[j]:e[j + 1]].mean(axis=(0, 1)) for j in range(size)] for i in range(size)])
    a = out[..., 3:4]
    out[..., :3] = np.where(a > 1e-6, out[..., :3] / np.maximum(a, 1e-6), 0)
    return out


shell_img, shell = load(SHELL)
if shell.shape[:2] != (675, 1080):
    raise SystemExit("Unexpected shell size")
left, right = shell[Y0:Y1, X0 - 1, :3], shell[Y0:Y1, X1 + 1, :3]
for k, x in enumerate(range(X0, X1 + 1)):
    t = (k + 1) / (X1 - X0 + 2)
    shell[Y0:Y1, x, :3] = left * (1 - t) + right * t
_, logo = load(LOGO)
mark = resize(crop(logo), SIZE)
y, x = int(round(CY - SIZE / 2)), int(round(CX - SIZE / 2))
a = mark[..., 3:4]
shell[y:y + SIZE, x:x + SIZE, :3] = mark[..., :3] * a + shell[y:y + SIZE, x:x + SIZE, :3] * (1 - a)
shell[..., 3] = 1
shell_img.pixels[:] = shell[::-1].ravel().tolist()
shell_img.filepath_raw = SHELL
shell_img.file_format = "PNG"
shell_img.save()
