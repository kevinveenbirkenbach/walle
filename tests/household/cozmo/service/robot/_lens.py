from __future__ import annotations

import io
import math
import struct

import numpy as np
from PIL import Image
from pycozmo import camera
from pycozmo.charger_detection import RING_WIDTH, draw_marker

from ._world import World, wrap

WIDTH, HEIGHT = 320, 240
FOCUS, MIDDLE = 290.0, (160.0, 120.0)
MARKER_HEIGHT = 25.0
MARKER_PIXELS = 107.5
PLASTIC, LIGHT = 12, 60
QUANTIZATION = [
    16,
    11,
    12,
    14,
    12,
    10,
    16,
    14,
    13,
    14,
    18,
    17,
    16,
    19,
    24,
    40,
    26,
    24,
    22,
    22,
    24,
    49,
    35,
    37,
    29,
    40,
    58,
    51,
    61,
    60,
    57,
    51,
    56,
    55,
    64,
    72,
    92,
    78,
    64,
    68,
    87,
    69,
    55,
    56,
    80,
    109,
    81,
    87,
    95,
    98,
    103,
    104,
    103,
    62,
    77,
    113,
    121,
    112,
    100,
    120,
    92,
    101,
    103,
    99,
]


def calibration() -> bytes:
    values = (FOCUS, FOCUS, *MIDDLE, 0.0, HEIGHT, WIDTH, *([0.0] * 8))
    return struct.pack(camera.CameraCalibration.NV_FORMAT, *values)


def _pixel(point: np.ndarray, head_angle: float) -> tuple[float, float] | None:
    eye = camera.camera_to_robot(np.zeros(3), head_angle)
    ahead, left, up = point - eye
    c, s = math.cos(head_angle), math.sin(head_angle)
    depth, height = c * ahead + s * up, c * up - s * ahead
    if depth < 20.0:
        return None
    return MIDDLE[0] - FOCUS * left / depth, MIDDLE[1] - FOCUS * height / depth


def _corners(world: World, width: float, height: float) -> list[np.ndarray] | None:
    dx, dy = world.charger.x - world.x, world.charger.y - world.y
    c, s = math.cos(world.heading), math.sin(world.heading)
    ahead, left = dx * c + dy * s, dy * c - dx * s
    facing = wrap(world.charger.angle - world.heading)
    if world.charger_hidden or ahead * math.cos(facing) + left * math.sin(facing) >= 0:
        return None
    right = np.array([-math.sin(facing), math.cos(facing), 0.0])
    middle = np.array([ahead, left, MARKER_HEIGHT])
    up = np.array([0.0, 0.0, 1.0])
    return [middle + right * a * width / 2 + up * b * height / 2 for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]


def photograph(world: World, head_angle: float) -> Image.Image:
    marker = Image.fromarray((PLASTIC + LIGHT * draw_marker(MARKER_PIXELS)).astype(np.uint8))
    scale = RING_WIDTH / MARKER_PIXELS
    corners = _corners(world, marker.width * scale, marker.height * scale)
    picture = Image.new("L", (WIDTH, HEIGHT), PLASTIC)
    pixels = [_pixel(corner, head_angle) for corner in corners] if corners else [None]
    if any(pixel is None for pixel in pixels):
        return picture
    inside = [(0, 0), (marker.width, 0), (marker.width, marker.height), (0, marker.height)]
    rows, values = [], []
    for (u, v), (column, row) in zip(pixels, inside, strict=True):
        rows += [[u, v, 1, 0, 0, 0, -column * u, -column * v], [0, 0, 0, u, v, 1, -row * u, -row * v]]
        values += [column, row]
    shape = np.linalg.solve(np.array(rows, dtype=float), np.array(values, dtype=float))
    size = (WIDTH, HEIGHT)
    seen = marker.transform(size, Image.Transform.PERSPECTIVE, shape, Image.Resampling.BILINEAR)
    mask = Image.new("L", marker.size, 255).transform(size, Image.Transform.PERSPECTIVE, shape)
    picture.paste(seen, mask=mask)
    return picture


def pack(picture: Image.Image) -> bytes:
    out = io.BytesIO()
    picture.save(out, "JPEG", qtables=[QUANTIZATION], optimize=False)
    data = out.getvalue()
    scan = data.index(b"\xff\xda")
    begin = scan + 2 + int.from_bytes(data[scan + 2 : scan + 4], "big")
    return b"\x00" + data[begin:-2].replace(b"\xff\x00", b"\xff")
