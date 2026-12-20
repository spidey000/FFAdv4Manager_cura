"""Render the sliced STL into a GX-compatible thumbnail comment without a GPU."""
from __future__ import annotations

import base64
import math
import re
import struct
from io import BytesIO
from typing import Iterator

from PIL import Image

from ffadv4manager.core.gx_converter import BMP_HEIGHT, BMP_WIDTH

_SUPERSAMPLE = 4
_SIZE = (_SUPERSAMPLE * BMP_WIDTH, _SUPERSAMPLE * BMP_HEIGHT)
_PADDING = 4 * _SUPERSAMPLE
_AZIMUTH = math.radians(45)
_ELEVATION = math.radians(30)
_COS_A, _SIN_A = math.cos(_AZIMUTH), math.sin(_AZIMUTH)
_COS_E, _SIN_E = math.cos(_ELEVATION), math.sin(_ELEVATION)
_BINARY_VERTICES = struct.Struct('<9f')
_ASCII_VERTEX = re.compile(rb'^[ \t]*vertex[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\S+)', re.M | re.I)
_Point = tuple[float, float, float]
_Triangle = tuple[_Point, _Point, _Point]


def _vertices(stl: bytes) -> Iterator[_Point]:
    count = struct.unpack_from('<I', stl, 80)[0] if len(stl) >= 84 else 0
    if count and 84 + 50 * count == len(stl):
        for offset in range(84, len(stl), 50):
            ax, ay, az, bx, by, bz, cx, cy, cz = _BINARY_VERTICES.unpack_from(stl, offset + 12)
            yield ax, ay, az
            yield bx, by, bz
            yield cx, cy, cz
    else:
        for match in _ASCII_VERTEX.finditer(stl):
            x, y, z = match.groups()
            yield float(x), float(y), float(z)


def _camera_triangles(stl: bytes) -> Iterator[_Triangle]:
    def to_camera(x: float, y: float, z: float) -> _Point:
        forward = x * _COS_A + y * _SIN_A
        return y * _COS_A - x * _SIN_A, z * _COS_E - forward * _SIN_E, forward * _COS_E + z * _SIN_E

    vertices = _vertices(stl)
    for a, b, c in zip(vertices, vertices, vertices):
        if all(math.isfinite(value) for point in (a, b, c) for value in point):
            yield to_camera(*a), to_camera(*b), to_camera(*c)


def _shade(a: _Point, b: _Point, c: _Point) -> int:
    ux, uy, uz = (b[i] - a[i] for i in range(3))
    vx, vy, vz = (c[i] - a[i] for i in range(3))
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    length = math.hypot(nx, ny, nz)
    # Two-sided diffuse light from above and left of the camera.
    return 0 if not length else 80 + round(160 * abs(-0.4 * nx + 0.6 * ny + 0.65 * nz) / length)


def _draw_triangle(points: _Triangle, gray: int, pixels: bytearray, depth: list[float]) -> None:
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = points
    width, height = _SIZE
    left = max(0, math.ceil(min(ax, bx, cx) - 0.5))
    right = min(width - 1, math.floor(max(ax, bx, cx) - 0.5))
    top = max(0, math.ceil(min(ay, by, cy) - 0.5))
    bottom = min(height - 1, math.floor(max(ay, by, cy) - 0.5))
    if left > right or top > bottom:
        return
    area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if not area:
        return
    du_dx, dv_dx = (by - cy) / area, (cy - ay) / area
    du_dy, dv_dy = (cx - bx) / area, (ax - cx) / area
    dx = left + 0.5 - cx
    for y in range(top, bottom + 1):
        dy = y + 0.5 - cy
        u, v = du_dx * dx + du_dy * dy, dv_dx * dx + dv_dy * dy
        for index in range(y * width + left, y * width + right + 1):
            w = 1 - u - v
            if min(u, v, w) >= -1e-9:
                # Inverse camera depth, unlike depth itself, is linear in screen space.
                nearer = u * az + v * bz + w * cz
                if nearer > depth[index]:
                    depth[index] = nearer
                    pixels[index] = gray
            u += du_dx
            v += dv_dx


def _render(stl: bytes) -> Image.Image | None:
    xmin = ymin = zmin = math.inf
    xmax = ymax = zmax = -math.inf
    for triangle in _camera_triangles(stl):
        for x, y, z in triangle:
            xmin, xmax = min(xmin, x), max(xmax, x)
            ymin, ymax = min(ymin, y), max(ymax, y)
            zmin, zmax = min(zmin, z), max(zmax, z)
    span = max(xmax - xmin, ymax - ymin, zmax - zmin)
    if span <= 0 or not math.isfinite(span):
        return None

    width, height = _SIZE
    scale_x = (width - 2 * _PADDING) / (xmax - xmin) if xmax > xmin else math.inf
    scale_y = (height - 2 * _PADDING) / (ymax - ymin) if ymax > ymin else math.inf
    # Fit the whole mesh at the closest depth, so perspective cannot crop it.
    # Normalize by span so the same shape has the same perspective at any scale.
    focal = min(scale_x, scale_y) * span * 3
    center_x, center_y = (xmin + xmax) / 2, (ymin + ymax) / 2
    eye_z = zmax + 3 * span

    def project(x: float, y: float, z: float) -> _Point:
        inv_depth = 1 / (eye_z - z)
        return width / 2 + (x - center_x) * focal * inv_depth, height / 2 - (y - center_y) * focal * inv_depth, inv_depth

    pixels = bytearray(width * height)
    depth = [0.0] * len(pixels)
    for a, b, c in _camera_triangles(stl):
        gray = _shade(a, b, c)
        if gray:
            _draw_triangle((project(*a), project(*b), project(*c)), gray, pixels, depth)
    if not any(pixels):
        return None
    return Image.frombytes('L', _SIZE, bytes(pixels)).resize((BMP_WIDTH, BMP_HEIGHT), Image.Resampling.LANCZOS)


def thumbnail_comment(stl: bytes) -> str:
    """Encode a perspective view of the print plate as standard G-code comments."""
    image = _render(stl)
    if image is None:
        return ''
    png = BytesIO()
    image.save(png, format='PNG')
    encoded = base64.b64encode(png.getvalue()).decode('ascii')
    rows = (f'; {encoded[i:i + 76]}\n' for i in range(0, len(encoded), 76))
    return f'; thumbnail begin {BMP_WIDTH}x{BMP_HEIGHT} {len(encoded)}\n' + ''.join(rows) + '; thumbnail end\n'
