# Changelog

All notable changes to Universal AI Game Studio will be documented in this file.

## [0.1.0] - 2026-12-13
### Added
- Initial repository scaffold and governed MVP implementation per UAGS-HB-001 v1.0.0.
- Tauri 2 Rust desktop shell (`shell/`) with sidecar handshake, Windows Job Object supervision, and 7 capability-scoped IPC commands.
- Python FastAPI backend (`backend/uags`) with layered architecture (L2-L5, L7), SQLite WAL + Alembic baseline migration, job scheduler with memory guard & cancellation, permission gateway + hash-chained audit log, safe tool registry/executor, DAG workflow validator & executor, model provider abstraction (null, ollama, llama_cpp_server, openai_compatible), backup/restore, and diagnostics bundle.
- Engine-neutral adapter protocol (`adapters/uags_adapter_api`) with Unity 6 (`uags_unity_adapter` + `com.uags.bridge`) and Blender 3.6/4.x (`uags_blender_adapter`) adapters.
- Genre templates (`open-world-survival`, `horror-walking-sim`, `puzzle-grid`), hardware profile (`config/hardware_profile.json`), presets, and offline repository catalogue.
- React + TypeScript desktop UI (`ui/`) with design tokens, accessibility landmarks, virtualised logs, dashboard, projects, jobs, approvals, workflows, engines, backups, catalogue, providers, and diagnostics.
