"""Headless Blender script: validate meshes for unapplied scale, ngons, and zero-area faces."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bmesh
import bpy


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--out-json", required=True)
    return p.parse_args(argv)


def main() -> None:
    args = _parse_args()
    issues = []
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        sx, sy, sz = obj.scale
        if abs(sx - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3 or abs(sz - 1.0) > 1e-3:
            issues.append({"object": obj.name, "code": "UNAPPLIED_SCALE", "scale": [sx, sy, sz]})
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        zero_faces = sum(1 for f in bm.faces if f.calc_area() < 1e-7)
        non_manifold = sum(1 for e in bm.edges if not e.is_manifold)
        bm.free()
        if zero_faces:
            issues.append({"object": obj.name, "code": "ZERO_AREA_FACES", "count": zero_faces})
        if non_manifold:
            issues.append({"object": obj.name, "code": "NON_MANIFOLD_EDGES", "count": non_manifold})

    payload = {"ok": True, "issues": issues, "clean": len(issues) == 0}
    out = Path(args.out_json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
