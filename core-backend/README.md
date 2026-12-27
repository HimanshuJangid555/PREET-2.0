# PREET Core Backend / Orchestrator (`core-backend/`)

**Recommended Stack:** Python 3.12+ with FastAPI, Pydantic, and SQLite + FTS5 (Part 1.B, 1.C, Part 2).

## Structure

- `api/v1/` — Local versioned HTTP endpoints (`/health`, `/profile`, `/auth`, `/devices`, `/pairing`, `/capabilities`, `/tasks`, `/memory`, `/models`, `/resources`, `/settings`, `/audit`) and WebSocket `/events`
- `services/` — Strict service boundaries:
  - `profile_service/` — Owner profile and lock state
  - `auth_service/` — Local credentials and trusted-device approvals
  - `context_service/` — Short-term session references and expiry
  - `intent_service/` — Rule-based Hindi/English/Hinglish intent & entity extraction
  - `planner_service/` — Optional local LLM planner (outputs typed actions only)
  - `policy_service/` — Risk classification (low/medium/high) and approval rules
  - `capability_service/` — Per-device capability registry
  - `task_service/` — State machine, queue, cancellation, retries, verification
  - `device_service/` — Pairing state machine, mDNS/BLE discovery, heartbeat, revocation
  - `agent_gateway/` — Authenticated TLS transport to platform agents
  - `memory_service/` — Long-term preferences and searchable history
  - `speech_service/` — Push-to-talk STT, local TTS, optional wake-word lifecycle
  - `resource_service/` — Measured RAM, CPU, disk, battery, and Ultra/Balanced/Advanced profiles
  - `audit_service/` — Privacy-conscious event history (secrets redacted)
- `engines/`
  - `llm/` — Optional `llama.cpp` GGUF adapter (loaded on demand, never auto-downloaded)
  - `speech/` — Local STT (`whisper.cpp` / `Vosk`), TTS (`Piper`), optional wake-word (`openWakeWord`)
- `db/`
  - `migrations/` — Schema migrations from v1
  - `fts5/` — Folder-scoped local search index
- `schemas/` — Pydantic request/response and typed action schemas
- `storage/` — Local-only runtime directories (`db/`, `models/`, `voice_packs/`, `indexes/`, `logs/`)
