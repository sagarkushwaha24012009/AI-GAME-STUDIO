"""Verify UAGS repository layout, file-size ceiling (<800 lines), and banned security anti-patterns."""

from __future__ import annotations

import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
REQUIRED_DIRS = [
    "shell",
    "ui",
    "backend",
    "adapters",
    "templates",
    "presets",
    "config",
    "catalogue",
    "scripts",
    ".github/workflows",
]


def _uses_shell_true(source: str) -> bool:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.keyword)
            and node.arg == "shell"
            and isinstance(node.value, ast.Constant)
            and node.value.value is True
        ):
            return True
    return False


def main() -> int:
    errors: list[str] = []
    for d in REQUIRED_DIRS:
        if not (ROOT / d).is_dir():
            errors.append(f"Missing required directory: {d}")

    for base in (ROOT / "backend" / "uags", ROOT / "adapters", ROOT / "ui" / "src", ROOT / "shell" / "src"):
        if not base.exists():
            continue
        for f in base.rglob("*"):
            if not f.is_file() or f.suffix not in {".py", ".ts", ".tsx", ".rs"}:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            lines = text.splitlines()
            if len(lines) > 800:
                errors.append(f"File exceeds 800-line ceiling ({len(lines)} lines): {f.relative_to(ROOT)}")
            if f.suffix == ".py" and _uses_shell_true(text):
                errors.append(f"Forbidden shell=True AST call found in: {f.relative_to(ROOT)}")

    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print("STRUCTURE_AND_POLICY_CHECKS_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
