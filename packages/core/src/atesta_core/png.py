"""The size of a PNG, read from its bytes (consultancy-brand spec).

Enough to refuse what is not one whole picture, with no image library in a network-facing
service: the signature, every chunk's length and checksum, and nothing after the end.
"""

import zlib

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_OVERHEAD = 12  # length, type and checksum around each chunk's data
_HEADER = 13


def png_size(data: bytes) -> tuple[int, int] | None:
    """Width and height in pixels, or None when the bytes are not exactly one PNG."""
    if not data.startswith(_SIGNATURE):
        return None
    at, size, pixels = len(_SIGNATURE), None, False
    while at + _OVERHEAD <= len(data):
        length = int.from_bytes(data[at : at + 4])
        kind, end = data[at + 4 : at + 8], at + 8 + length
        if end + 4 > len(data):
            return None
        if zlib.crc32(data[at + 4 : end]) != int.from_bytes(data[end : end + 4]):
            return None
        if size is None:
            if kind != b"IHDR" or length != _HEADER:
                return None
            size = (
                int.from_bytes(data[at + 8 : at + 12]),
                int.from_bytes(data[at + 12 : at + 16]),
            )
        pixels = pixels or kind == b"IDAT"
        at = end + 4
        if kind == b"IEND":
            return size if at == len(data) and pixels and min(size) > 0 else None
    return None
