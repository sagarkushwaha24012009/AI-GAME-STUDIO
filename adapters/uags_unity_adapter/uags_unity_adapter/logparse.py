"""Unity Editor & batchmode log parser (Ch. 21.4)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_MARKER_RE = re.compile(r"\[UAGS_MARKER:([A-Z0-9_]+)\]")
_CS_ERR_RE = re.compile(r"^(.+?)\((\d+),(\d+)\):\s*error\s+(CS\d+):\s*(.+)$")
_NUNIT_SUMMARY_RE = re.compile(r"Tests:\s*(\d+),\s*Passed:\s*(\d+),\s*Failed:\s*(\d+)")


@dataclass(slots=True)
class UnityLogSummary:
    markers: list[str] = field(default_factory=list)
    compiler_errors: list[dict[str, Any]] = field(default_factory=list)
    fatal_lines: list[str] = field(default_factory=list)
    warnings_count: int = 0
    tests_total: int = 0
    tests_passed: int = 0
    tests_failed: int = 0

    def has_failures(self) -> bool:
        return bool(self.compiler_errors or self.fatal_lines or self.tests_failed > 0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "markers": self.markers,
            "compiler_errors": self.compiler_errors,
            "fatal_lines": self.fatal_lines,
            "warnings_count": self.warnings_count,
            "tests_total": self.tests_total,
            "tests_passed": self.tests_passed,
            "tests_failed": self.tests_failed,
        }


def parse_unity_log(text: str) -> UnityLogSummary:
    summary = UnityLogSummary()
    for line in text.splitlines():
        m_mark = _MARKER_RE.search(line)
        if m_mark:
            summary.markers.append(m_mark.group(1))
        m_cs = _CS_ERR_RE.match(line.strip())
        if m_cs:
            summary.compiler_errors.append(
                {
                    "file": m_cs.group(1),
                    "line": int(m_cs.group(2)),
                    "col": int(m_cs.group(3)),
                    "code": m_cs.group(4),
                    "message": m_cs.group(5),
                }
            )
            continue
        if "Scripts have compiler errors" in line or "Fatal Error!" in line or "Aborting batchmode" in line:
            summary.fatal_lines.append(line.strip()[:300])
        elif "warning CS" in line or ": warning " in line.lower():
            summary.warnings_count += 1
        m_test = _NUNIT_SUMMARY_RE.search(line)
        if m_test:
            summary.tests_total = int(m_test.group(1))
            summary.tests_passed = int(m_test.group(2))
            summary.tests_failed = int(m_test.group(3))
    return summary
