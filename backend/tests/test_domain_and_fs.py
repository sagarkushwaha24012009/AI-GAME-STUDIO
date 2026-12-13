"""Domain invariants, path confinement, DB UNC guard, and secret store security tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from uags.domain.audit import GENESIS_HASH, AuditRecordView, compute_audit_hash, verify_audit_chain
from uags.domain.errors import IllegalTransition
from uags.domain.job import assert_job_transition
from uags.errors import AppError, ErrorCode
from uags.infra.db import is_unc_network_path, make_engine
from uags.infra.fs import atomic_write_bytes, resolve_inside_root
from uags.infra.secrets import SecretStore


@pytest.mark.security
@pytest.mark.parametrize(
    "bad_rel",
    [
        "../outside.txt",
        "sub/../../escape.txt",
        r"\\server\share\file.txt",
        "//server/share/file.txt",
        r"C:\Windows\System32\cmd.exe",
        "Assets/file.txt:hidden_ads",
        "Assets/CON",
        "Assets/NUL.txt",
        "Assets/COM1.cs",
        "Assets/trailing.",
        "Assets/trailing ",
    ],
)
def test_resolve_inside_root_blocks_unsafe_paths(tmp_path: Path, bad_rel: str) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    with pytest.raises(AppError) as exc_info:
        resolve_inside_root(root, bad_rel)
    assert exc_info.value.code == ErrorCode.SEC_001


def test_resolve_inside_root_accepts_clean_paths_and_atomic_write(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    target = resolve_inside_root(root, "Assets/Scripts/Player.cs")
    atomic_write_bytes(target, b"public class Player {}")
    assert target.read_text(encoding="utf-8") == "public class Player {}"


@pytest.mark.security
def test_db_refuses_unc_network_share() -> None:
    assert is_unc_network_path(r"\\nas\uags\db.sqlite")
    with pytest.raises(AppError) as exc_info:
        make_engine(Path(r"\\nas\uags\db.sqlite"))
    assert exc_info.value.code == ErrorCode.DB_005


def test_job_state_machine_enforces_legal_transitions() -> None:
    assert_job_transition("queued", "running")
    assert_job_transition("running", "succeeded")
    with pytest.raises(IllegalTransition):
        assert_job_transition("succeeded", "running")


def test_audit_hash_chain_detects_tampering() -> None:
    r1_hash = compute_audit_hash(
        GENESIS_HASH, "01", "2026-01-01T00:00:00Z", "user", "test.one", "sub", "{}"
    )
    r2_hash = compute_audit_hash(
        r1_hash, "02", "2026-01-01T00:00:01Z", "user", "test.two", "sub", "{}"
    )
    rows = [
        AuditRecordView("01", "2026-01-01T00:00:00Z", "user", "test.one", "sub", "{}", GENESIS_HASH, r1_hash),
        AuditRecordView("02", "2026-01-01T00:00:01Z", "user", "test.two", "sub", "{}", r1_hash, r2_hash),
    ]
    assert verify_audit_chain(rows) == (True, None)

    # Tamper with record 1 action
    tampered = [
        AuditRecordView("01", "2026-01-01T00:00:00Z", "user", "EVIL", "sub", "{}", GENESIS_HASH, r1_hash),
        rows[1],
    ]
    ok, bad_id = verify_audit_chain(tampered)
    assert not ok
    assert bad_id == "01"


@pytest.mark.security
def test_secret_store_roundtrip_and_invalid_names(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "secrets")
    store.put_secret("openai_key", "sk-super-secret-value-1234567890")
    assert store.list_names() == [{"name": "openai_key", "has_value": True}]
    assert store.get_secret("openai_key") == "sk-super-secret-value-1234567890"
    assert store.delete_secret("openai_key") is True
    assert store.get_secret("openai_key") is None

    with pytest.raises(AppError):
        store.put_secret("../bad", "val")
