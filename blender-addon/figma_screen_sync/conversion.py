from .constants import DESIGN_DPI


def pixels_to_mm(pixels: int, dpi: float = DESIGN_DPI) -> float:
    if pixels <= 0 or dpi <= 0:
        raise ValueError("Pixels and DPI must be positive")
    return round(pixels * 25.4 / dpi, 5)


def physical_size_mm(
    width_px: int,
    height_px: int,
    dpi: float = DESIGN_DPI,
) -> tuple[float, float]:
    return pixels_to_mm(width_px, dpi), pixels_to_mm(height_px, dpi)
