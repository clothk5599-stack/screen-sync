import re

from .models import GeneratedNames


def sanitize_name(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip())
    return re.sub(r"_+", "_", normalized).strip("_") or "Screen"


def _mm(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def build_names(
    frame_name: str,
    width_px: int,
    height_px: int,
    width_mm: float,
    height_mm: float,
) -> GeneratedNames:
    base = sanitize_name(frame_name)
    size = f"{_mm(width_mm)}x{_mm(height_mm)}mm"
    return GeneratedNames(
        object_name=f"{base}_{size}",
        material_name=f"{base}_{size}_Screen",
        image_name=f"{base}_{width_px}x{height_px}px",
    )
