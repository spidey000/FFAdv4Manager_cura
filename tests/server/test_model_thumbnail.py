import math
import struct
from io import BytesIO

import pytest
from PIL import Image

from ffadv4manager.core.gx_converter.thumbnail import extract_thumbnail_bmp
from server.model_thumbnail import thumbnail_comment


def _stl(triangles, encoding):
    if encoding == 'binary':
        return bytes(80) + struct.pack('<I', len(triangles)) + b''.join(
            struct.pack('<12fH', 0, 0, 0, *(n for point in tri for n in point), 0)
            for tri in triangles
        )
    lines = ['solid part']
    for tri in triangles:
        lines.extend(('facet normal 0 0 0', 'outer loop'))
        lines.extend(f'vertex {x} {y} {z}' for x, y, z in tri)
        lines.extend(('endloop', 'endfacet'))
    return '\r\n'.join([*lines, 'endsolid part']).encode()


def _bmp(stl):
    comment = thumbnail_comment(stl)
    return Image.open(BytesIO(extract_thumbnail_bmp(comment.splitlines()))).convert('L')


def _silhouette(image):
    return image.point(lambda value: 255 if value >= 40 else 0)


@pytest.mark.parametrize('encoding', ['binary', 'ascii'])
def test_square_shows_elevation_and_azimuth_in_gx_thumbnail(encoding):
    a, b, c, d = (0, 0, 0), (20, 0, 0), (20, 20, 0), (0, 20, 0)
    mask = _silhouette(_bmp(_stl([(a, b, c), (a, c, d)], encoding)))
    left, top, right, bottom = mask.getbbox()
    assert mask.size == (80, 60)
    assert left == 80 - right  # X and Y edges have equal apparent lengths.
    assert 60 <= right - left <= 65
    assert 0.47 < (bottom - top) / (right - left) < 0.55  # sin(30°) for a level face.
    widths = [sum(bool(mask.getpixel((x, y))) for x in range(80)) for y in range(60)]
    widest = widths.index(max(widths))
    assert min(widths[top:bottom]) < 6  # A diamond, not an axis-aligned rectangle.
    assert bottom - widest > widest - top  # Near half of the diamond is larger.


def test_subpixel_detail_is_antialiased_in_gx_thumbnail():
    def rectangle(left, bottom, right, top):
        # A surface facing the 45°/30° camera so its footprint is predictable.
        q = math.sqrt(0.5)
        a, b, c, d = [
            (-(u + v / 2) * q, (u - v / 2) * q, v * math.sqrt(0.75))
            for u, v in [(left, bottom), (right, bottom), (right, top), (left, top)]
        ]
        return [(a, b, c), (a, c, d)]

    corners = rectangle(-18, -13, -16, -11) + rectangle(16, 11, 18, 13)
    # This strip covers y=17.06–17.22 px, between the old 2× sample points.
    image = _bmp(_stl(corners + rectangle(-12, 6.39, 12, 6.47), 'binary'))
    assert image.getpixel((40, 12)) == 0
    assert 20 <= image.getpixel((40, 17)) < image.getpixel((74, 6))


def _box(x, y, z):
    corners = [(a, b, c) for c in (0, z) for b in (0, y) for a in (0, x)]
    faces = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
    triangles = []
    for i, j, k, l in faces:
        a, b, c, d = (corners[n] for n in (i, j, k, l))
        triangles.extend(((a, b, c), (a, c, d)))
    return triangles


@pytest.mark.parametrize('dimensions', [(180, 8, 8), (8, 8, 180)])
def test_off_center_model_fits_in_frame_and_occludes_hidden_faces(dimensions):
    triangles = _box(*dimensions)
    center = _bmp(_stl(triangles, 'binary'))
    moved = [tuple((x + 112, y - 93, z + 42) for x, y, z in tri) for tri in reversed(triangles)]
    image = _bmp(_stl(moved, 'binary'))
    assert image.tobytes() == center.tobytes()
    left, top, right, bottom = _silhouette(image).getbbox()
    assert 3 <= left < right <= 77
    assert 3 <= top < bottom <= 57
    assert (right - left) >= 55 or (bottom - top) >= 42
    assert len({v for v in image.tobytes() if v > 100}) > 2
