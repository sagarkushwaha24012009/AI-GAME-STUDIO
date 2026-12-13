"""Blender 3.6 vs 4.x version capability and API normalization helpers (Ch. 22.2)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_BLENDER_VER_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


@dataclass(frozen=True, slots=True)
class BlenderVersionProfile:
    major: int
    minor: int
    patch: int
    eevee_engine: str
    principled_specular_socket: str
    supports_gltf_draco: bool = True

    @property
    def version_str(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


def parse_blender_version(raw: str) -> tuple[int, int, int]:
    m = _BLENDER_VER_RE.search(raw)
    if not m:
        return (3, 6, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def profile_for_version(raw_version: str) -> BlenderVersionProfile:
    maj, min_, pat = parse_blender_version(raw_version)
    if (maj, min_) >= (4, 2):
        eevee = "BLENDER_EEVEE_NEXT"
    else:
        eevee = "BLENDER_EEVEE"
    spec_socket = "Specular IOR Level" if maj >= 4 else "Specular"
    return BlenderVersionProfile(
        major=maj,
        minor=min_,
        patch=pat,
        eevee_engine=eevee,
        principled_specular_socket=spec_socket,
        supports_gltf_draco=True,
    )
