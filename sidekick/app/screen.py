"""Screenshot sizing and the mapping between screenshot pixels and the real screen."""
import io
import math

from PIL import Image


def fit_size(width: int, height: int, max_edge: int, max_tokens: int) -> tuple[int, int]:
    """Largest size with the same shape that fits Claude's image limits (28-pixel patches)."""

    def fits(w: int, h: int) -> bool:
        return (
            math.ceil(w / 28) * 28 <= max_edge
            and math.ceil(h / 28) * 28 <= max_edge
            and math.ceil(w / 28) * math.ceil(h / 28) <= max_tokens
        )

    if fits(width, height):
        return width, height
    if height > width:
        h, w = fit_size(height, width, max_edge, max_tokens)
        return w, h
    aspect = width / height
    lo, hi = 1, width  # lo always fits, hi never does
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if fits(mid, max(round(mid / aspect), 1)):
            lo = mid
        else:
            hi = mid
    return lo, max(round(lo / aspect), 1)


def to_jpeg(image: Image.Image, size: tuple[int, int] | None = None) -> bytes:
    if size and size != image.size:
        image = image.resize(size, Image.LANCZOS)
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=85)
    return out.getvalue()
