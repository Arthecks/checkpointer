"""Losslessly recompress PNG image data at zlib level 9 (pixels and filters unchanged)."""
import struct
import sys
import zlib


def recompress(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    chunks, i, idat = [], 8, b""
    while i < len(data):
        n, kind = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + n]
        i += 12 + n
        if kind == b"IDAT":
            idat += body
            if b"IDAT" not in [c[0] for c in chunks]:
                chunks.append((b"IDAT", None))
        else:
            chunks.append((kind, body))
    packed = zlib.compress(zlib.decompress(idat), 9)
    out = [data[:8]]
    for kind, body in chunks:
        body = packed if kind == b"IDAT" else body
        out.append(struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body)))
    open(path, "wb").write(b"".join(out))


for p in sys.argv[1:]:
    recompress(p)
