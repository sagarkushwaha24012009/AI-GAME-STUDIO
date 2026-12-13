"""Headless Blender script: version-aware EEVEE thumbnail render."""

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
    out_png = Path(args.output)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT" if bpy.app.version >= (4, 2, 0) else "BLENDER_EEVEE"
    scene.render.resolution_x = 512
    scene.render.resolution_y = 512
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)

    payload = {
        "ok": out_png.is_file() and out_png.stat().st_size > 0,
        "render_engine": scene.render.engine,
        "output": str(out_png),
        "bytes": out_png.stat().st_size if out_png.is_file() else 0,
    }
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
