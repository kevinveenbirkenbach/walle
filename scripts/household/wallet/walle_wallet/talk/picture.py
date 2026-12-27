import struct
import zlib

import qrcode

DOT = 8
MAGIC = b"\x89PNG\r\n\x1a\n"
GREY, BITS = 0, 8


def piece(name, data):
    whole = name + data
    return struct.pack(">I", len(data)) + whole + struct.pack(">I", zlib.crc32(whole))


def draw(text):
    """Args:
        text: what the picture shall hold.

    Returns:
        A picture to scan, as the bytes of a PNG file.
    """
    code = qrcode.QRCode()
    code.add_data(text)
    dots = code.get_matrix()
    rows = [b"\x00" + b"".join((b"\x00" if dark else b"\xff") * DOT for dark in row) for row in dots for _ in range(DOT)]
    size = len(dots) * DOT
    head = struct.pack(">IIBBBBB", size, size, BITS, GREY, 0, 0, 0)
    return MAGIC + piece(b"IHDR", head) + piece(b"IDAT", zlib.compress(b"".join(rows))) + piece(b"IEND", b"")
