"""Bounded structural checks for non-interlaced Blender PNG output."""
import struct
import zlib


def check(stream, checksum=None):
    def take(size):
        block = stream.read(size)
        if len(block) != size:
            raise EOFError
        if checksum is not None:
            checksum.update(block)
        return block

    try:
        if take(8) != b"\x89PNG\r\n\x1a\n":
            return "corrupt"
        decoder = zlib.decompressobj()
        stride = total = count = 0
        while True:
            length, kind = struct.unpack(">I4s", take(8))
            if not stride and kind != b"IHDR":
                return "corrupt"
            if kind == b"IHDR" and (stride or length != 13):
                return "corrupt"
            crc = zlib.crc32(kind)
            while length:
                data = take(min(length, 65536))
                length -= len(data)
                crc = zlib.crc32(data, crc)
                if kind == b"IHDR":
                    w, h, depth, color, compression, method, interlace = struct.unpack(">IIBBBBB", data)
                    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
                    if not w or not h or compression or method:
                        return "corrupt"
                    if not channels or depth not in (8, 16) or interlace:
                        return "unsupported"
                    stride = 1 + w * channels * (depth // 8)
                    total = h * stride
                    if total > 512 * 1024 * 1024:
                        return "unsupported"
                if kind == b"IDAT":
                    while data:
                        block = decoder.decompress(data, 65536)
                        if decoder.unused_data or count + len(block) > total:
                            return "corrupt"
                        if any(v > 4 for v in block[(-count) % stride::stride]):
                            return "corrupt"
                        count += len(block)
                        data = decoder.unconsumed_tail
                if kind == b"IEND":
                    return "corrupt"
            if struct.unpack(">I", take(4))[0] != crc:
                return "corrupt"
            if kind == b"IEND":
                if not decoder.eof or count != total or stream.read(1):
                    return "corrupt"
                return "valid"
    except EOFError:
        return "incomplete"
    except zlib.error:
        return "corrupt"
