"""A multiresolution Win32 icon following the workbench's network symbol."""

from struct import pack


def _color(x, y):
    if max(abs(x) - 20, 0) ** 2 + max(abs(y) - 20, 0) ** 2 > 11**2:
        return None
    x, y = abs(x), abs(y)
    if (x - 18) ** 2 + y * y < 5**2 or (x**2 + (y - 16) ** 2) < 4.6**2:
        return (246, 252, 250)
    if (
        (y < 1.9 and x < 26)
        or (x <= 8 and abs(y - 16) < 1.9)
        or (7 <= x <= 19 and abs(1.6 * (18 - x) - y) < 3.4)
    ):
        return (89, 226, 190)
    return (17, 49, 68)


def _bitmap(n):
    raw = bytearray()
    for row in reversed(range(n)):
        for col in range(n):
            colors = [
                _color((col + i / 4 + 0.125) * 64 / n - 32, (row + j / 4 + 0.125) * 64 / n - 32)
                for i in range(4)
                for j in range(4)
            ]
            solid = [rgb for rgb in colors if rgb]
            if not solid:
                raw.extend(bytes(4))
            else:
                raw.extend(sum(rgb[k] for rgb in solid) // len(solid) for k in (2, 1, 0))
                raw.append(round(255 * len(solid) / 16))
    header = pack("<IiiHHIIiiII", 40, n, 2 * n, 1, 32, 0, len(raw), 0, 0, 0, 0)
    return header + raw + bytes(((n + 31) // 32) * 4 * n)


def icon():
    sizes = (16, 24, 32, 48, 64, 128)
    head = pack("<HHH", 0, 1, len(sizes))
    data = b""
    for n in sizes:
        image = _bitmap(n)
        head += pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(image), 6 + 16 * len(sizes) + len(data))
        data += image
    return head + data
