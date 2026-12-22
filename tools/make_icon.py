"""Draws the app icon and writes PNG, ICO and ICNS files. Standard library only."""

import struct
import zlib
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "grab_video" / "assets"
RED = (230, 33, 41)
WHITE = (255, 255, 255)


def in_rounded(x, y, left, top, right, bottom, radius):
    if not (left <= x <= right and top <= y <= bottom):
        return False
    dx = max(left + radius - x, 0, x - (right - radius))
    dy = max(top + radius - y, 0, y - (bottom - radius))
    return dx * dx + dy * dy <= radius * radius


def colour_at(x, y):
    """Colour at a point of a 1x1 canvas, or None where it is transparent."""
    if not in_rounded(x, y, 0.04, 0.04, 0.96, 0.96, 0.22):
        return None
    stem = in_rounded(x, y, 0.43, 0.20, 0.57, 0.52, 0.03)
    head = 0.45 <= y <= 0.66 and abs(x - 0.5) <= 0.21 * (0.66 - y) / 0.21
    tray = in_rounded(x, y, 0.26, 0.72, 0.74, 0.81, 0.045)
    return WHITE if stem or head or tray else RED


def png(size, samples=4):
    rows = bytearray()
    for py in range(size):
        rows.append(0)
        for px in range(size):
            hits = [c for sy in range(samples) for sx in range(samples)
                    if (c := colour_at((px + (sx + 0.5) / samples) / size,
                                       (py + (sy + 0.5) / samples) / size))]
            if hits:
                rows.extend(round(sum(c[i] for c in hits) / len(hits)) for i in range(3))
                rows.append(round(255 * len(hits) / samples ** 2))
            else:
                rows.extend((0, 0, 0, 0))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def ico(images):
    offset = 6 + 16 * len(images)
    entries = b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return struct.pack("<HHH", 0, 1, len(images)) + entries + b"".join(data for _, data in images)


def icns(images):
    kinds = {128: b"ic07", 256: b"ic08", 512: b"ic09"}
    body = b"".join(kinds[size] + struct.pack(">I", len(data) + 8) + data for size, data in images)
    return b"icns" + struct.pack(">I", len(body) + 8) + body


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    images = {size: png(size) for size in (16, 32, 48, 64, 128, 256, 512)}
    (ASSETS / "icon.png").write_bytes(images[256])
    (ASSETS / "icon.ico").write_bytes(ico([(s, images[s]) for s in (16, 32, 48, 64, 128, 256)]))
    (ASSETS / "icon.icns").write_bytes(icns([(s, images[s]) for s in (128, 256, 512)]))


if __name__ == "__main__":
    main()
