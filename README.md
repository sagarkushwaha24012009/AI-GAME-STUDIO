# Universal AI Game Studio (UAGS)

A local-first Windows desktop application that coordinates specialist AI agents to plan, build, test, optimise, and package multi-genre games under explicit, auditable permissions on constrained consumer hardware.

Implemented according to **UAGS-HB-001** (`v1.0.0`).

## Architecture

- **L0 Shell** (`shell/`): Tauri 2 Rust desktop shell, sidecar supervisor, capability-scoped IPC (`7` commands).
- **L1 Interface** (`ui/`): React 19 + TypeScript + Vite + Tailwind CSS + TanStack Query + Zustand.
- **L2–L5, L7 Backend** (`backend/`): Python 3.12+ FastAPI sidecar over loopback-only ephemeral port with per-launch Bearer token, SQLite (WAL) + Alembic migrations, job scheduler, permission gateway, tool registry, DAG workflow engine, model provider abstraction, and backup/diagnostics.
- **L6 Adapters** (`adapters/`): Engine-neutral `uags_adapter_api` protocol with `uags_unity_adapter` (including C# companion package `com.uags.bridge`) and `uags_blender_adapter` (`-b -P` scripts).
- **Data** (`templates/`, `presets/`, `config/`, `catalogue/`): Genre templates, permission/routing presets, hardware capability profile, and offline repository catalogue.

## Build Units

`shell/`, `ui/`, and `backend/` are independent build units with their own lockfiles and dependencies.

## Quick Start (Development)

```powershell
# Backend
python -m venv .venv
.venv\Scripts\pip install -e backend[dev]
.venv\Scripts\python -m uags --port 8765

# Frontend
npm --prefix ui install
npm --prefix ui run dev

# Tests
.venv\Scripts\pytest backend/tests
```
