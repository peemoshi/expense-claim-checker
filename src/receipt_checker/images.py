"""Image hashing for duplicate photos, including slightly cropped ones."""

import io

from PIL import Image

HASH_SIZE = 16  # 256 bits
# Each photo is also hashed with its edges cut by these shares. A cropped copy then
# lines up with one of them, which one plain hash can't do.
INSETS = (0.0, 0.02, 0.03, 0.04)


def _difference_hash(picture: Image.Image) -> int:
    """Is each cell of a small grey copy brighter than its right neighbour?"""
    pixels = picture.resize((HASH_SIZE + 1, HASH_SIZE), Image.Resampling.LANCZOS).tobytes()
    bits = 0
    for y in range(HASH_SIZE):
        for x in range(HASH_SIZE):
            left = y * (HASH_SIZE + 1) + x
            bits = bits << 1 | (pixels[left] > pixels[left + 1])
    return bits


def photo_hashes(image: bytes) -> tuple[int, ...]:
    picture = Image.open(io.BytesIO(image)).convert("L")
    picture.thumbnail((400, 400), Image.Resampling.LANCZOS)
    width, height = picture.size
    return tuple(
        _difference_hash(picture.crop((round(width * i), round(height * i), round(width * (1 - i)), round(height * (1 - i)))))
        for i in INSETS
    )


def photo_distance(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    """Smallest number of different bits between one whole photo and any inset of the other."""
    return min(min((a[0] ^ other).bit_count() for other in b), min((b[0] ^ other).bit_count() for other in a))
