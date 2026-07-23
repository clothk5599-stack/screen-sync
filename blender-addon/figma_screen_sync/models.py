from dataclasses import dataclass


@dataclass(frozen=True)
class GeneratedNames:
    object_name: str
    material_name: str
    image_name: str


@dataclass(frozen=True)
class ScreenSource:
    kind: str
    frame_name: str
    file_key: str | None = None
    node_id: str | None = None


@dataclass(frozen=True)
class ScreenPayload:
    source: ScreenSource
    width_px: int
    height_px: int
    export_scale: float
    image_bytes: bytes
