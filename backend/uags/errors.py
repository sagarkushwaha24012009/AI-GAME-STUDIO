"""Error taxonomy, AppError hierarchy, and HTTP status mapping.

Layer: L2/L3/L4 shared contract (Ch. 9.3, Ch. 39.1).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


@dataclass(frozen=True)
class ErrorMeta:
    """Metadata attached to every stable UAGS error code."""

    http_status: int
    retryable: bool
    meaning: str


class ErrorCode(StrEnum):
    """Stable UAGS-<AREA>-<NNN> error codes (Ch. 9.3)."""

    GEN_001 = "UAGS-GEN-001"  # Validation failed (schema)
    GEN_002 = "UAGS-GEN-002"  # Missing or invalid session token
    GEN_003 = "UAGS-GEN-003"  # Permission denied by policy
    GEN_004 = "UAGS-GEN-004"  # Entity not found
    GEN_005 = "UAGS-GEN-005"  # State conflict
    GEN_006 = "UAGS-GEN-006"  # Semantically invalid request
    GEN_007 = "UAGS-GEN-007"  # Local rate limit hit
    GEN_008 = "UAGS-GEN-008"  # Unhandled backend error
    GEN_009 = "UAGS-GEN-009"  # Backend starting or shutting down

    PRJ_001 = "UAGS-PRJ-001"  # Project not found
    PRJ_002 = "UAGS-PRJ-002"  # Path outside workspace root
    PRJ_003 = "UAGS-PRJ-003"  # Project root missing or not a directory
    PRJ_004 = "UAGS-PRJ-004"  # Project already registered

    JOB_001 = "UAGS-JOB-001"  # Job already finished
    JOB_002 = "UAGS-JOB-002"  # Cancel requested but job is not cancellable
    JOB_003 = "UAGS-JOB-003"  # Scheduler saturated (concurrency limit)
    JOB_004 = "UAGS-JOB-004"  # Job timed out
    JOB_005 = "UAGS-JOB-005"  # Job crashed in a non-retryable step

    AGT_001 = "UAGS-AGT-001"  # No provider configured
    AGT_002 = "UAGS-AGT-002"  # Token or cost budget exhausted
    AGT_003 = "UAGS-AGT-003"  # Provider returned an invalid response
    AGT_004 = "UAGS-AGT-004"  # Agent attempted a tool outside its grants

    ENG_101 = "UAGS-ENG-101"  # Engine not installed
    ENG_102 = "UAGS-ENG-102"  # Engine version unsupported by adapter
    ENG_103 = "UAGS-ENG-103"  # Project locked by a running editor
    ENG_104 = "UAGS-ENG-104"  # Another engine operation is in progress
    ENG_105 = "UAGS-ENG-105"  # Engine exited non-zero
    ENG_106 = "UAGS-ENG-106"  # Engine operation timed out
    ENG_107 = "UAGS-ENG-107"  # Engine log could not be parsed

    AST_001 = "UAGS-AST-001"  # Asset failed validation
    AST_002 = "UAGS-AST-002"  # Asset licence unknown; blocked for commercial export
    AST_003 = "UAGS-AST-003"  # Asset hash mismatch
    AST_004 = "UAGS-AST-004"  # Import already staged by another job

    GIT_001 = "UAGS-GIT-001"  # Not a Git repository
    GIT_002 = "UAGS-GIT-002"  # Operation requires approval
    GIT_003 = "UAGS-GIT-003"  # Working tree not clean

    MCP_001 = "UAGS-MCP-001"  # MCP server failed health check
    MCP_002 = "UAGS-MCP-002"  # MCP tool not approved
    MCP_003 = "UAGS-MCP-003"  # MCP tool call timed out

    SEC_001 = "UAGS-SEC-001"  # Path traversal attempt blocked
    SEC_002 = "UAGS-SEC-002"  # Command not on the allowlist
    SEC_003 = "UAGS-SEC-003"  # Secret store unavailable

    DB_001 = "UAGS-DB-001"    # Database integrity failure
    DB_002 = "UAGS-DB-002"    # Database schema newer than supported
    DB_005 = "UAGS-DB-005"    # Database path is a network share

    BAK_001 = "UAGS-BAK-001"  # Backup verification failed

    AUTH_001 = "UAGS-AUTH-001"  # Invalid or missing Bearer token
    FS_001 = "UAGS-FS-001"      # Path outside workspace roots
    FS_002 = "UAGS-FS-002"      # File or directory not found
    FS_003 = "UAGS-FS-003"      # Binary/unreadable file
    PERM_001 = "UAGS-PERM-001"  # Restricted action denied
    PERM_002 = "UAGS-PERM-002"  # Approval required for impactive action
    NET_001 = "UAGS-NET-001"    # Outbound network disabled by offline policy
    PROV_001 = "UAGS-PROV-001"  # Provider missing or disabled
    PROV_002 = "UAGS-PROV-002"  # Provider request failed
    PROV_003 = "UAGS-PROV-003"  # Provider daily token quota reached
    TOOL_001 = "UAGS-TOOL-001"  # Unknown tool
    TOOL_002 = "UAGS-TOOL-002"  # Tool argument schema invalid
    TOOL_003 = "UAGS-TOOL-003"  # Tool execution timed out
    TOOL_004 = "UAGS-TOOL-004"  # Tool execution failed
    WF_001 = "UAGS-WF-001"      # Workflow not found
    WF_002 = "UAGS-WF-002"      # Workflow validation failed
    ENG_002 = "UAGS-ENG-002"    # Unsupported engine or action
    ENG_003 = "UAGS-ENG-003"    # Engine action failed
    PROJ_001 = "UAGS-PROJ-001"  # Project not found (alias)
    PROJ_002 = "UAGS-PROJ-002"  # Project already exists / conflict


ERROR_CATALOG: dict[ErrorCode, ErrorMeta] = {
    ErrorCode.GEN_001: ErrorMeta(400, False, "Validation failed (schema)"),
    ErrorCode.GEN_002: ErrorMeta(401, False, "Missing or invalid session token"),
    ErrorCode.GEN_003: ErrorMeta(403, False, "Permission denied by policy"),
    ErrorCode.GEN_004: ErrorMeta(404, False, "Entity not found"),
    ErrorCode.GEN_005: ErrorMeta(409, False, "State conflict"),
    ErrorCode.GEN_006: ErrorMeta(422, False, "Semantically invalid request"),
    ErrorCode.GEN_007: ErrorMeta(429, True, "Local rate limit hit"),
    ErrorCode.GEN_008: ErrorMeta(500, True, "Unhandled backend error"),
    ErrorCode.GEN_009: ErrorMeta(503, True, "Backend starting or shutting down"),
    ErrorCode.PRJ_001: ErrorMeta(404, False, "Project not found"),
    ErrorCode.PRJ_002: ErrorMeta(403, False, "Path outside workspace root"),
    ErrorCode.PRJ_003: ErrorMeta(409, False, "Project root missing or not a directory"),
    ErrorCode.PRJ_004: ErrorMeta(409, False, "Project already registered"),
    ErrorCode.JOB_001: ErrorMeta(409, False, "Job already finished"),
    ErrorCode.JOB_002: ErrorMeta(409, False, "Cancel requested but job is not cancellable"),
    ErrorCode.JOB_003: ErrorMeta(503, True, "Scheduler saturated (concurrency limit)"),
    ErrorCode.JOB_004: ErrorMeta(504, True, "Job timed out"),
    ErrorCode.JOB_005: ErrorMeta(500, True, "Job crashed in a non-retryable step"),
    ErrorCode.AGT_001: ErrorMeta(409, False, "No provider configured"),
    ErrorCode.AGT_002: ErrorMeta(429, True, "Token or cost budget exhausted"),
    ErrorCode.AGT_003: ErrorMeta(500, True, "Provider returned an invalid response"),
    ErrorCode.AGT_004: ErrorMeta(403, False, "Agent attempted a tool outside its grants"),
    ErrorCode.ENG_101: ErrorMeta(404, False, "Engine not installed"),
    ErrorCode.ENG_102: ErrorMeta(409, False, "Engine version unsupported by adapter"),
    ErrorCode.ENG_103: ErrorMeta(409, False, "Project locked by a running editor"),
    ErrorCode.ENG_104: ErrorMeta(409, False, "Another engine operation is in progress"),
    ErrorCode.ENG_105: ErrorMeta(500, False, "Engine exited non-zero"),
    ErrorCode.ENG_106: ErrorMeta(504, True, "Engine operation timed out"),
    ErrorCode.ENG_107: ErrorMeta(500, False, "Engine log could not be parsed"),
    ErrorCode.AST_001: ErrorMeta(422, False, "Asset failed validation"),
    ErrorCode.AST_002: ErrorMeta(409, False, "Asset licence unknown; blocked for commercial export"),
    ErrorCode.AST_003: ErrorMeta(409, False, "Asset hash mismatch"),
    ErrorCode.AST_004: ErrorMeta(409, False, "Import already staged by another job"),
    ErrorCode.GIT_001: ErrorMeta(409, False, "Not a Git repository"),
    ErrorCode.GIT_002: ErrorMeta(403, False, "Operation requires approval"),
    ErrorCode.GIT_003: ErrorMeta(409, False, "Working tree not clean"),
    ErrorCode.MCP_001: ErrorMeta(409, False, "MCP server failed health check"),
    ErrorCode.MCP_002: ErrorMeta(403, False, "MCP tool not approved"),
    ErrorCode.MCP_003: ErrorMeta(504, True, "MCP tool call timed out"),
    ErrorCode.SEC_001: ErrorMeta(403, False, "Path traversal attempt blocked"),
    ErrorCode.SEC_002: ErrorMeta(403, False, "Command not on the allowlist"),
    ErrorCode.SEC_003: ErrorMeta(500, False, "Secret store unavailable"),
    ErrorCode.DB_001: ErrorMeta(500, False, "Database integrity failure"),
    ErrorCode.DB_002: ErrorMeta(409, False, "Database schema newer than supported"),
    ErrorCode.DB_005: ErrorMeta(400, False, "Database path is a network share"),
    ErrorCode.BAK_001: ErrorMeta(500, False, "Backup verification failed"),
    ErrorCode.AUTH_001: ErrorMeta(401, False, "Missing or invalid session token"),
    ErrorCode.FS_001: ErrorMeta(403, False, "Path outside workspace roots"),
    ErrorCode.FS_002: ErrorMeta(404, False, "File or directory not found"),
    ErrorCode.FS_003: ErrorMeta(422, False, "Binary or unreadable file"),
    ErrorCode.PERM_001: ErrorMeta(403, False, "Restricted action denied"),
    ErrorCode.PERM_002: ErrorMeta(403, False, "Approval required for impactive action"),
    ErrorCode.NET_001: ErrorMeta(403, False, "Outbound network disabled by offline policy"),
    ErrorCode.PROV_001: ErrorMeta(404, False, "Provider not found or disabled"),
    ErrorCode.PROV_002: ErrorMeta(502, True, "Provider request failed"),
    ErrorCode.PROV_003: ErrorMeta(429, False, "Provider daily token limit exceeded"),
    ErrorCode.TOOL_001: ErrorMeta(404, False, "Tool not registered"),
    ErrorCode.TOOL_002: ErrorMeta(400, False, "Tool arguments failed schema validation"),
    ErrorCode.TOOL_003: ErrorMeta(504, True, "Tool execution timed out"),
    ErrorCode.TOOL_004: ErrorMeta(500, False, "Tool execution failed"),
    ErrorCode.WF_001: ErrorMeta(404, False, "Workflow not found"),
    ErrorCode.WF_002: ErrorMeta(422, False, "Workflow validation failed"),
    ErrorCode.ENG_002: ErrorMeta(400, False, "Unsupported engine or action"),
    ErrorCode.ENG_003: ErrorMeta(500, False, "Engine execution failed"),
    ErrorCode.PROJ_001: ErrorMeta(404, False, "Project not found"),
    ErrorCode.PROJ_002: ErrorMeta(409, False, "Project root conflict"),
}


class AppError(Exception):
    """Structured application error mapped directly to the API error envelope."""

    def __init__(
        self,
        code: ErrorCode | str,
        message: str,
        hint: str = "Inspect the technical details or check diagnostics logs.",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = ErrorCode(code) if isinstance(code, str) else code
        self.message = message
        self.hint = hint
        self.details = details or {}
        super().__init__(f"[{self.code.value}] {message}")

    @property
    def http_status(self) -> int:
        return ERROR_CATALOG[self.code].http_status

    @property
    def retryable(self) -> bool:
        return ERROR_CATALOG[self.code].retryable

    def to_envelope(self, request_id: str) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code.value,
                "message": self.message,
                "hint": self.hint,
                "details": self.details,
                "retryable": self.retryable,
                "request_id": request_id,
            }
        }
