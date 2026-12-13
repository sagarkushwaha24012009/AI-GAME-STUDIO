"""Resource governor and memory/disk admission checks via psutil.

Layer: L5 infrastructure (Ch. 3.4, Ch. 30.2, Ch. 39.1).
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

import psutil


@dataclass(frozen=True)
class MemorySnapshot:
    total_mb: int
    available_mb: int
    used_mb: int
    percent: float
    swap_sin_bytes: int
    disk_free_gb: float


class ResourceGovernor:
    """Samples physical memory and disk headroom for conservative heavy-job admission."""

    def __init__(self, data_dir: Path, memory_floor_mb: int = 2048, disk_floor_gb: int = 5) -> None:
        self.data_dir = data_dir
        self.memory_floor_mb = memory_floor_mb
        self.disk_floor_gb = disk_floor_gb

    def snapshot(self) -> MemorySnapshot:
        vm = psutil.virtual_memory()
        try:
            swap_sin = int(psutil.swap_memory().sin)
        except Exception:
            swap_sin = 0
        disk_path = self.data_dir if self.data_dir.exists() else self.data_dir.parent
        du = shutil.disk_usage(disk_path)
        return MemorySnapshot(
            total_mb=int(vm.total // (1024 * 1024)),
            available_mb=int(vm.available // (1024 * 1024)),
            used_mb=int((vm.total - vm.available) // (1024 * 1024)),
            percent=float(vm.percent),
            swap_sin_bytes=swap_sin,
            disk_free_gb=round(du.free / (1024 ** 3), 2),
        )

    def can_admit_heavy(self, estimated_peak_mb: int) -> tuple[bool, str | None, bool]:
        """Return (allowed, reason_if_not, is_disk_block)."""
        snap = self.snapshot()
        if snap.disk_free_gb < self.disk_floor_gb:
            return False, f"Less than {self.disk_floor_gb} GB free disk space ({snap.disk_free_gb} GB free).", True
        required = estimated_peak_mb + self.memory_floor_mb
        if snap.available_mb < required:
            return (
                False,
                f"Needs {required} MB available RAM (peak {estimated_peak_mb} + floor {self.memory_floor_mb}), only {snap.available_mb} MB free.",
                False,
            )
        return True, None, False
