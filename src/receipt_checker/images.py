"""Image hashing for duplicate photos."""

import io

from PIL import Image

HASH_SIZE = 16  # 256 bits


def image_hash(image: bytes) -> int:
    """Difference hash: is each cell of a small grey copy brighter than its right neighbour?"""
    small = Image.open(io.BytesIO(image)).convert("L").resize((HASH_SIZE + 1, HASH_SIZE), Image.Resampling.LANCZOS)
    pixels = small.tobytes()
    bits = 0
    for y in range(HASH_SIZE):
        for x in range(HASH_SIZE):
            left = y * (HASH_SIZE + 1) + x
            bits = bits << 1 | (pixels[left] > pixels[left + 1])
    return bits


def hash_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()
