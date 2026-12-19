"""SQLite persistence layer for Carbon Coach activities, users, campus groups, and telemetry.

Production-hardened with WAL mode, foreign keys, busy timeouts, composite indexes,
and deterministic connection cleanup via context managers.
"""

from contextlib import contextmanager
import json
import sqlite3
import os
from datetime import datetime, timezone
from typing import Iterator, List, Dict, Any, Optional

DEFAULT_DB_PATH = os.environ.get("SQLITE_DB_PATH", "carbon_coach.db")
DEFAULT_BUSY_TIMEOUT_MS = int(os.environ.get("SQLITE_BUSY_TIMEOUT_MS", "5000"))
DEFAULT_CONNECT_TIMEOUT_S = float(os.environ.get("SQLITE_CONNECT_TIMEOUT_S", "30.0"))


def get_db_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Creates a sqlite3 connection configured for concurrent access."""
    conn = sqlite3.connect(db_path, timeout=DEFAULT_CONNECT_TIMEOUT_S, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute(f"PRAGMA busy_timeout={DEFAULT_BUSY_TIMEOUT_MS};")
    return conn


@contextmanager
def db_session(db_path: str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Context manager guaranteeing commit/rollback and deterministic connection close."""
    conn = get_db_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str = DEFAULT_DB_PATH, create_indexes: bool = True) -> None:
    """Initializes SQLite schema, indexes, and telemetry table if not already present."""
    with db_session(db_path) as conn:
        cursor = conn.cursor()

        # User profiles & group mappings (hostel, department)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                name TEXT,
                group_id TEXT DEFAULT 'campus_general',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Logged activities
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                category TEXT NOT NULL,
                details JSON NOT NULL,
                kg_co2e REAL NOT NULL,
                activity_date TEXT NOT NULL,
                group_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
            )
        """)

        # Per-turn agent evaluation & audit telemetry
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS eval_telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT,
                user_id TEXT,
                session_id TEXT,
                active_agent TEXT,
                tool_calls_count INTEGER DEFAULT 0,
                tool_names JSON,
                tool_latency_ms REAL DEFAULT 0.0,
                end_to_end_latency_ms REAL DEFAULT 0.0,
                audit_passed INTEGER,
                first_pass_audit_passed INTEGER,
                repair_triggered INTEGER DEFAULT 0,
                post_repair_grounded INTEGER,
                audit_latency_ms REAL DEFAULT 0.0,
                ungrounded_count INTEGER DEFAULT 0,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        if create_indexes:
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_activities_user ON activities(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_activities_date ON activities(activity_date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_activities_group ON activities(group_id)")
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_activities_user_created ON activities(user_id, created_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_activities_group_created ON activities(group_id, created_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_activities_user_date ON activities(user_id, activity_date)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_activities_group_date ON activities(group_id, activity_date)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_eval_telemetry_created ON eval_telemetry(created_at)"
            )


def check_db_health(db_path: str = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Verifies SQLite reachability, WAL mode, and foreign key enforcement."""
    with db_session(db_path) as conn:
        journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        conn.execute("SELECT 1;").fetchone()
    return {
        "ok": True,
        "journal_mode": journal_mode,
        "foreign_keys": bool(foreign_keys),
        "db_path": db_path,
    }


def log_eval_telemetry(
    *,
    request_id: Optional[str] = None,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    active_agent: Optional[str] = None,
    tool_calls_count: int = 0,
    tool_names: Optional[List[str]] = None,
    tool_latency_ms: float = 0.0,
    end_to_end_latency_ms: float = 0.0,
    audit_passed: Optional[bool] = None,
    first_pass_audit_passed: Optional[bool] = None,
    repair_triggered: bool = False,
    post_repair_grounded: Optional[bool] = None,
    audit_latency_ms: float = 0.0,
    ungrounded_count: int = 0,
    notes: Optional[str] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> int:
    """Persists a single turn's structured observability metrics into eval_telemetry."""
    init_db(db_path)
    with db_session(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO eval_telemetry (
                request_id, user_id, session_id, active_agent,
                tool_calls_count, tool_names, tool_latency_ms, end_to_end_latency_ms,
                audit_passed, first_pass_audit_passed, repair_triggered,
                post_repair_grounded, audit_latency_ms, ungrounded_count, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                user_id,
                session_id,
                active_agent,
                int(tool_calls_count),
                json.dumps(tool_names or []),
                round(float(tool_latency_ms), 3),
                round(float(end_to_end_latency_ms), 3),
                None if audit_passed is None else int(bool(audit_passed)),
                None if first_pass_audit_passed is None else int(bool(first_pass_audit_passed)),
                int(bool(repair_triggered)),
                None if post_repair_grounded is None else int(bool(post_repair_grounded)),
                round(float(audit_latency_ms), 3),
                int(ungrounded_count),
                notes,
            ),
        )
        return int(cursor.lastrowid)


def get_eval_telemetry(
    limit: int = 100,
    db_path: str = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """Retrieves recent telemetry rows for observability inspection."""
    init_db(db_path)
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM eval_telemetry ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "request_id": r["request_id"],
            "user_id": r["user_id"],
            "session_id": r["session_id"],
            "active_agent": r["active_agent"],
            "tool_calls_count": r["tool_calls_count"],
            "tool_names": json.loads(r["tool_names"]) if r["tool_names"] else [],
            "tool_latency_ms": r["tool_latency_ms"],
            "end_to_end_latency_ms": r["end_to_end_latency_ms"],
            "audit_passed": None if r["audit_passed"] is None else bool(r["audit_passed"]),
            "first_pass_audit_passed": (
                None if r["first_pass_audit_passed"] is None else bool(r["first_pass_audit_passed"])
            ),
            "repair_triggered": bool(r["repair_triggered"]),
            "post_repair_grounded": (
                None if r["post_repair_grounded"] is None else bool(r["post_repair_grounded"])
            ),
            "audit_latency_ms": r["audit_latency_ms"],
            "ungrounded_count": r["ungrounded_count"],
            "notes": r["notes"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def register_user(
    user_id: str,
    name: Optional[str] = None,
    group_id: str = "campus_general",
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Registers or updates a user profile and group assignment."""
    init_db(db_path)
    with db_session(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (user_id, name, group_id)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                name = COALESCE(excluded.name, users.name),
                group_id = COALESCE(excluded.group_id, users.group_id)
        """, (user_id, name, group_id))
    return {"user_id": user_id, "name": name, "group_id": group_id}


def log_activity(
    user_id: str,
    category: str,
    details: Dict[str, Any],
    kg_co2e: float,
    activity_date: Optional[str] = None,
    group_id: Optional[str] = None,
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Persists a verified carbon footprint activity into SQLite."""
    init_db(db_path)
    
    # Ensure date string is in YYYY-MM-DD format
    if not activity_date:
        activity_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    else:
        # validate/clean ISO format
        try:
            parsed = datetime.fromisoformat(activity_date.replace("Z", "+00:00"))
            activity_date = parsed.strftime("%Y-%m-%d")
        except ValueError:
            # Fallback if already YYYY-MM-DD
            activity_date = str(activity_date)[:10]

    with db_session(db_path) as conn:
        cursor = conn.cursor()

        # Fetch user's group if not supplied
        if not group_id:
            cursor.execute("SELECT group_id FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            group_id = row["group_id"] if row else "campus_general"

        # Ensure user exists in users table
        cursor.execute("""
            INSERT OR IGNORE INTO users (user_id, group_id)
            VALUES (?, ?)
        """, (user_id, group_id))

        cursor.execute("""
            INSERT INTO activities (user_id, category, details, kg_co2e, activity_date, group_id)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, category, json.dumps(details), float(kg_co2e), activity_date, group_id))

        activity_id = cursor.lastrowid

    return {
        "status": "success",
        "activity_id": activity_id,
        "user_id": user_id,
        "category": category,
        "details": details,
        "kg_co2e": round(float(kg_co2e), 4),
        "activity_date": activity_date,
        "group_id": group_id,
    }


def get_activities(
    user_id: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = 50,
    db_path: str = DEFAULT_DB_PATH
) -> List[Dict[str, Any]]:
    """Retrieves logged activities for a user with optional date filtering."""
    init_db(db_path)
    query = "SELECT * FROM activities WHERE user_id = ?"
    params: List[Any] = [user_id]

    if start_date:
        query += " AND activity_date >= ?"
        params.append(start_date[:10])
    if end_date:
        query += " AND activity_date <= ?"
        params.append(end_date[:10])
    if category:
        query += " AND category = ?"
        params.append(category)

    query += " ORDER BY activity_date DESC, id DESC LIMIT ?"
    params.append(limit)

    with db_session(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()

        activities = []
        for r in rows:
            activities.append({
                "id": r["id"],
                "user_id": r["user_id"],
                "category": r["category"],
                "details": json.loads(r["details"]) if r["details"] else {},
                "kg_co2e": r["kg_co2e"],
                "activity_date": r["activity_date"],
                "group_id": r["group_id"],
                "created_at": r["created_at"],
            })
        return activities
