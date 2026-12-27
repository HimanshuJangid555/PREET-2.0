"""SQLite database initialization, migrations, and FTS5 helper for PREET Core."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Optional

MIGRATIONS = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS owner_profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            display_name TEXT NOT NULL DEFAULT 'Owner',
            language TEXT NOT NULL DEFAULT 'hinglish',
            response_style TEXT NOT NULL DEFAULT 'concise',
            resource_profile TEXT NOT NULL DEFAULT 'balanced',
            pin_hash TEXT,
            pin_salt TEXT,
            is_locked INTEGER NOT NULL DEFAULT 0,
            active_core_host TEXT NOT NULL DEFAULT 'macos-primary',
            auto_execute_low_risk INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS devices (
            device_id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            platform TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'agent',
            trust_state TEXT NOT NULL DEFAULT 'discovered',
            is_online INTEGER NOT NULL DEFAULT 0,
            endpoint_url TEXT,
            public_key_fingerprint TEXT,
            capabilities_json TEXT NOT NULL DEFAULT '[]',
            permissions_json TEXT NOT NULL DEFAULT '{}',
            last_seen TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS pairing_codes (
            code TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS tasks (
            task_id TEXT PRIMARY KEY,
            action_id TEXT NOT NULL,
            raw_input TEXT NOT NULL,
            normalized_input TEXT NOT NULL,
            corrected_from TEXT,
            intent TEXT NOT NULL,
            capability TEXT NOT NULL,
            target_device_id TEXT NOT NULL,
            parameters_json TEXT NOT NULL DEFAULT '{}',
            risk TEXT NOT NULL,
            required_permission TEXT NOT NULL,
            state TEXT NOT NULL,
            approval_id TEXT,
            idempotency_key TEXT NOT NULL UNIQUE,
            verified INTEGER NOT NULL DEFAULT 0,
            result_message TEXT,
            result_data_json TEXT NOT NULL DEFAULT '{}',
            error_code TEXT,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS approvals (
            approval_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            target_device_id TEXT NOT NULL,
            capability TEXT NOT NULL,
            parameters_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            second_factor_verified INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS approved_folders (
            folder_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            path TEXT NOT NULL,
            label TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS intent_corrections (
            phrase TEXT PRIMARY KEY,
            canonical_phrase TEXT NOT NULL,
            capability TEXT,
            hit_count INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS preferences (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS audit_events (
            event_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            summary TEXT NOT NULL,
            device_id TEXT,
            task_id TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS file_index_fts USING fts5(
            device_id,
            folder_id,
            path,
            filename,
            extension
        );
        """,
    ),
    (
        2,
        """
        ALTER TABLE owner_profile ADD COLUMN operating_mode TEXT NOT NULL DEFAULT 'gui';
        ALTER TABLE owner_profile ADD COLUMN startup_enabled INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE owner_profile ADD COLUMN lock_screen_behavior TEXT NOT NULL DEFAULT 'safe_status_only';

        ALTER TABLE devices ADD COLUMN lock_state TEXT NOT NULL DEFAULT 'unknown';
        ALTER TABLE devices ADD COLUMN storage_free_gb REAL;

        CREATE TABLE IF NOT EXISTS goals (
            goal_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            raw_request TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PLANNED',
            steps_json TEXT NOT NULL DEFAULT '[]',
            assigned_agents_json TEXT NOT NULL DEFAULT '[]',
            evaluation_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS workflows (
            workflow_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            trigger_type TEXT NOT NULL,
            condition_json TEXT NOT NULL DEFAULT '{}',
            capability TEXT NOT NULL,
            target_device_id TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            last_run_at TEXT,
            last_result TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
            device_id,
            folder_id,
            path,
            title,
            snippet
        );
        """,
    ),
    (
        3,
        """
        ALTER TABLE owner_profile ADD COLUMN onboarded INTEGER NOT NULL DEFAULT 0;
        """,
    ),
    (
        4,
        """
        CREATE TABLE IF NOT EXISTS reminders (
            reminder_id TEXT PRIMARY KEY,
            message TEXT NOT NULL,
            due_at TEXT NOT NULL,
            recurrence TEXT NOT NULL DEFAULT 'once',
            weekday INTEGER,
            status TEXT NOT NULL DEFAULT 'pending',
            last_triggered_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS alerts (
            alert_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            device_id TEXT,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """,
    ),
    (
        5,
        """
        ALTER TABLE owner_profile ADD COLUMN force_halted INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE owner_profile ADD COLUMN voice_enrolled INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE owner_profile ADD COLUMN standby_timeout_sec INTEGER NOT NULL DEFAULT 60;

        CREATE TABLE IF NOT EXISTS contacts (
            contact_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS call_events (
            event_id TEXT PRIMARY KEY,
            caller_name TEXT NOT NULL,
            caller_number TEXT NOT NULL,
            source_app TEXT NOT NULL DEFAULT 'phone',
            during_busy INTEGER NOT NULL DEFAULT 0,
            call_count_in_window INTEGER NOT NULL DEFAULT 1,
            urgent_triggered INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS voice_templates (
            template_id TEXT PRIMARY KEY,
            owner_id INTEGER NOT NULL DEFAULT 1,
            features_json TEXT NOT NULL,
            sample_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """,
    ),
    (
        6,
        """
        CREATE TABLE IF NOT EXISTS feature_toggles (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        INSERT OR IGNORE INTO feature_toggles (key, value_json) VALUES
            ('proximity_auto_lock', 'false'),
            ('corner_hud_toast', 'true'),
            ('hfp_call_routing', 'true'),
            ('clipboard_sync', 'true'),
            ('file_browser_sync', 'true'),
            ('auto_pause_media', 'true'),
            ('low_ram_lite_mode', '"auto"'),
            ('show_network_ip', 'false');

        CREATE TABLE IF NOT EXISTS proximity_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id TEXT NOT NULL,
            node_role TEXT NOT NULL,
            event_type TEXT NOT NULL,
            rssi_ema REAL,
            detail TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        ALTER TABLE devices ADD COLUMN node_role TEXT DEFAULT 'sonam';
        ALTER TABLE devices ADD COLUMN battery_pct INTEGER DEFAULT -1;
        ALTER TABLE devices ADD COLUMN is_charging INTEGER DEFAULT 0;
        ALTER TABLE devices ADD COLUMN rssi_ema REAL DEFAULT -100.0;
        ALTER TABLE devices ADD COLUMN last_heartbeat_at TEXT;
        """,
    ),
    (
        7,
        """
        ALTER TABLE devices ADD COLUMN bt_name TEXT DEFAULT '';

        CREATE TABLE IF NOT EXISTS incoming_messages (
            msg_id TEXT PRIMARY KEY,
            sender TEXT NOT NULL,
            preview TEXT NOT NULL,
            source_app TEXT NOT NULL DEFAULT 'sms',
            device_id TEXT,
            dismissed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """,
    ),
    (
        9,
        """
        CREATE TABLE IF NOT EXISTS notifications (
            notif_id TEXT PRIMARY KEY,
            source_node TEXT NOT NULL DEFAULT 'local',
            category TEXT NOT NULL DEFAULT 'message',
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            sender TEXT NOT NULL DEFAULT '',
            source_app TEXT NOT NULL DEFAULT 'system',
            device_id TEXT,
            dismissed INTEGER NOT NULL DEFAULT 0,
            replied_text TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """,
    ),
]


class Database:
    """Thread-safe SQLite connection manager with automatic migrations."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            env_path = os.environ.get("PREET_DB_PATH")
            if env_path:
                db_path = Path(env_path)
            else:
                base = Path(__file__).resolve().parent.parent / "storage" / "db"
                base.mkdir(parents=True, exist_ok=True)
                db_path = base / "preet.db"
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._apply_migrations()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _apply_migrations(self) -> None:
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')));"
            )
            row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations;").fetchone()
            current = int(row["v"]) if row else 0
            for version, sql in MIGRATIONS:
                if version > current:
                    conn.executescript(sql)
                    conn.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (?);", (version,))
            conn.commit()
