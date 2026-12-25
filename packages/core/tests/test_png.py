import struct
import zlib

import pytest
from atesta_core.png import png_size


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width: int = 3, height: int = 2) -> bytes:
    rows = b"".join(b"\x00" + b"\x00" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def test_a_whole_picture_gives_its_size() -> None:
    assert png_size(png(3, 2)) == (3, 2)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"\xff\xd8\xff\xe0" + b"\x00" * 40,
        png()[:-1],
        png()[:20],
        png() + b"<script>",
        png()[:30] + b"\xff" + png()[31:],  # a checksum that does not match
        png(0, 2),
        b"\x89PNG\r\n\x1a\n" + chunk(b"IDAT", b"") + chunk(b"IEND", b""),
        png().replace(chunk(b"IDAT", zlib.compress(b"\x00" * 8)), b""),  # no pixels
        b"\x89PNG\r\n\x1a\n" + b"\xff\xff\xff\xffIHDR" + b"\x00" * 30,
    ],
)
def test_anything_else_is_refused(data: bytes) -> None:
    assert png_size(data) is None
