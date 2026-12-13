"""Headless Blender script: inspect scene objects, meshes, materials, and cameras."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--out-json", required=True)
    return p.parse_args(argv)


def main() -> None:
    args = _parse_args()
    objs = []
    for obj in bpy.data.objects:
        entry = {"name": obj.name, "type": obj.type, "location": [round(float(v), 4) for v in obj.location]}
        if obj.type == "MESH" and obj.data is not None:
            entry["vertices"] = len(obj.data.vertices)
            entry["polygons"] = len(obj.data.polygons)
        objs.append(entry)

    payload = {
        "ok": True,
        "blender_version": bpy.app.version_string,
        "scene": bpy.context.scene.name,
        "object_count": len(objs),
        "objects": objs[:200],
        "materials": [m.name for m in bpy.data.materials],
    }
    out = Path(args.out_json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
