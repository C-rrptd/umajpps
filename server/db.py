"""SQLite persistence, schema migrations, and backup/restore."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

MIGRATION_V1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS accounts (
    viewer_id INTEGER PRIMARY KEY AUTOINCREMENT,
    udid TEXT UNIQUE NOT NULL,
    auth_key TEXT NOT NULL,
    sid TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT 'Trainer',
    comment TEXT NOT NULL DEFAULT 'Private Server',
    tutorial_step INTEGER NOT NULL DEFAULT 0,
    leader_chara_id INTEGER NOT NULL DEFAULT 1001,
    leader_chara_dress_id INTEGER NOT NULL DEFAULT 100101,
    coin INTEGER NOT NULL DEFAULT 0,
    fcoin INTEGER NOT NULL DEFAULT 15000,
    fan INTEGER NOT NULL DEFAULT 0,
    tp INTEGER NOT NULL DEFAULT 100,
    rp INTEGER NOT NULL DEFAULT 5,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_cards (
    viewer_id INTEGER NOT NULL,
    card_id INTEGER NOT NULL,
    rarity INTEGER NOT NULL DEFAULT 3,
    talent_level INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    PRIMARY KEY (viewer_id, card_id),
    FOREIGN KEY (viewer_id) REFERENCES accounts(viewer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_charas (
    viewer_id INTEGER NOT NULL,
    chara_id INTEGER NOT NULL,
    PRIMARY KEY (viewer_id, chara_id),
    FOREIGN KEY (viewer_id) REFERENCES accounts(viewer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_support_cards (
    viewer_id INTEGER NOT NULL,
    support_card_id INTEGER NOT NULL,
    exp INTEGER NOT NULL DEFAULT 0,
    limit_break_count INTEGER NOT NULL DEFAULT 0,
    favorite_flag INTEGER NOT NULL DEFAULT 0,
    stock INTEGER NOT NULL DEFAULT 1,
    possess_time TEXT NOT NULL,
    PRIMARY KEY (viewer_id, support_card_id),
    FOREIGN KEY (viewer_id) REFERENCES accounts(viewer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_items (
    viewer_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    number INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (viewer_id, item_id),
    FOREIGN KEY (viewer_id) REFERENCES accounts(viewer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS trained_charas (
    trained_chara_id INTEGER PRIMARY KEY AUTOINCREMENT,
    viewer_id INTEGER NOT NULL,
    card_id INTEGER NOT NULL,
    speed INTEGER NOT NULL,
    stamina INTEGER NOT NULL,
    power INTEGER NOT NULL,
    guts INTEGER NOT NULL,
    wiz INTEGER NOT NULL,
    rank_score INTEGER NOT NULL,
    fans INTEGER NOT NULL DEFAULT 0,
    skill_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (viewer_id) REFERENCES accounts(viewer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS single_mode_runs (
    single_mode_chara_id INTEGER PRIMARY KEY AUTOINCREMENT,
    viewer_id INTEGER NOT NULL,
    card_id INTEGER NOT NULL,
    scenario_id INTEGER NOT NULL DEFAULT 1,
    turn INTEGER NOT NULL DEFAULT 1,
    max_turn INTEGER NOT NULL DEFAULT 72,
    speed INTEGER NOT NULL DEFAULT 100,
    stamina INTEGER NOT NULL DEFAULT 100,
    power INTEGER NOT NULL DEFAULT 100,
    guts INTEGER NOT NULL DEFAULT 100,
    wiz INTEGER NOT NULL DEFAULT 100,
    vital INTEGER NOT NULL DEFAULT 100,
    max_vital INTEGER NOT NULL DEFAULT 100,
    motivation INTEGER NOT NULL DEFAULT 3,
    fans INTEGER NOT NULL DEFAULT 1,
    skill_point INTEGER NOT NULL DEFAULT 120,
    status TEXT NOT NULL DEFAULT 'active',
    seed INTEGER NOT NULL DEFAULT 42,
    state_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (viewer_id) REFERENCES accounts(viewer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS gacha_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    viewer_id INTEGER NOT NULL,
    gacha_id INTEGER NOT NULL,
    draw_num INTEGER NOT NULL,
    seed INTEGER NOT NULL,
    results_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS race_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    viewer_id INTEGER NOT NULL,
    single_mode_chara_id INTEGER,
    race_program_id INTEGER NOT NULL,
    seed INTEGER NOT NULL,
    placement INTEGER NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS game_variables (
    key TEXT PRIMARY KEY,
    value_type TEXT NOT NULL,
    default_value TEXT NOT NULL,
    current_value TEXT NOT NULL,
    min_value TEXT,
    max_value TEXT,
    description TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS config_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target_key TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asset_swaps (
    asset_hash TEXT PRIMARY KEY,
    asset_name TEXT NOT NULL,
    category TEXT NOT NULL,
    override_path TEXT NOT NULL,
    backup_path TEXT,
    original_sha256 TEXT,
    override_sha256 TEXT NOT NULL,
    applied_to_disk INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
"""


EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gacha_slots (slot INTEGER PRIMARY KEY, target_id INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS live_swaps (
    from_id INTEGER PRIMARY KEY, to_id INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS endpoint_overrides (
    endpoint TEXT PRIMARY KEY, response_json TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS unhandled_endpoints (
    endpoint TEXT PRIMARY KEY, hits INTEGER NOT NULL DEFAULT 0, last_seen TEXT NOT NULL, last_keys TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS support_card_decks (
    viewer_id INTEGER NOT NULL, deck_id INTEGER NOT NULL, name TEXT NOT NULL DEFAULT '',
    cards_json TEXT NOT NULL DEFAULT '[0,0,0,0,0,0]',
    PRIMARY KEY (viewer_id, deck_id)
);
CREATE TABLE IF NOT EXISTS user_pieces (
    viewer_id INTEGER NOT NULL, piece_id INTEGER NOT NULL, number INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (viewer_id, piece_id)
);
CREATE TABLE IF NOT EXISTS user_kv (
    viewer_id INTEGER NOT NULL, k TEXT NOT NULL, v TEXT NOT NULL,
    PRIMARY KEY (viewer_id, k)
);
CREATE TABLE IF NOT EXISTS circles (
    circle_id INTEGER PRIMARY KEY AUTOINCREMENT, leader_viewer_id INTEGER NOT NULL, name TEXT NOT NULL,
    comment TEXT NOT NULL DEFAULT '', join_style INTEGER NOT NULL DEFAULT 0, policy INTEGER NOT NULL DEFAULT 0,
    make_time TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS circle_members (
    viewer_id INTEGER PRIMARY KEY, circle_id INTEGER NOT NULL, membership INTEGER NOT NULL DEFAULT 0, join_time TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def get_connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    with db_session(db_path) as conn:
        conn.executescript(MIGRATION_V1)
        conn.executescript(EXTRA_SCHEMA)
        row = conn.execute(
            "SELECT version FROM schema_migrations WHERE version = 1"
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (1, utc_now_iso()),
            )
            # Start viewer_id at a realistic 9-digit range
            conn.execute(
                "INSERT OR IGNORE INTO sqlite_sequence (name, seq) VALUES ('accounts', 100000000)"
            )


def backup_db(db_path: Path, backup_dir: Path, label: str = "manual") -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = backup_dir / f"private_server_{label}_{ts}.db"
    src = get_connection(db_path)
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dest


def restore_db(backup_file: Path, db_path: Path) -> None:
    if not backup_file.exists():
        raise FileNotFoundError(f"Backup not found: {backup_file}")
    src = sqlite3.connect(str(backup_file))
    dst = get_connection(db_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
