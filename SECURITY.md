# Security Policy

## Threat Model Summary (UAGS-HB-001 Chapter 32)

- **Trust boundaries**: Model output, MCP tool output, plugin code, asset files, and repository content are treated as **untrusted**. The WebView is **semi-trusted**. The Rust shell, Python backend core, SQLite database, and local user are **trusted**.
- **No shell execution**: External processes are spawned via `asyncio.create_subprocess_exec` with explicit `argv` lists and environment allowlists (`shell=True` is forbidden).
- **Path containment**: All file tools canonicalise and verify paths against the workspace/project root via `resolve_inside_root()`.
- **Loopback-only API**: The backend binds exclusively to `127.0.0.1` on an ephemeral port with a 256-bit per-launch Bearer token passed via `stdin` (never `argv`).
- **Secrets**: Credentials are stored via Windows DPAPI (`CryptProtectData`) and never persisted in SQLite plaintext, logs, or diagnostic bundles.
- **Permission tiers**: `safe` (read-only), `impactive` (human approval required), `restricted` (never granted to agents).
