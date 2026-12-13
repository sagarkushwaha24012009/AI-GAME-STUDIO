"""Headless Blender script: version-aware glTF 2.0 (.glb) export."""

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
    p.add_argument("--output", required=True)
    return p.parse_args(argv)


def main() -> None:
    args = _parse_args()
    out_glb = Path(args.output)
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out_glb), export_format="GLB")
    payload = {
        "ok": out_glb.is_file() and out_glb.stat().st_size > 0,
        "blender_version": bpy.app.version_string,
        "output": str(out_glb),
        "bytes": out_glb.stat().st_size if out_glb.is_file() else 0,
    }
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
