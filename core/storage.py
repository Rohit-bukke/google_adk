"""SQLite persistence layer for Carbon Coach activities, users, and campus groups.

Thread-safe, survives application restarts, and provides relational tracking.
"""

import json
import sqlite3
import os
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

DEFAULT_DB_PATH = os.environ.get("SQLITE_DB_PATH", "carbon_coach.db")


def get_db_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Creates a sqlite3 connection with dict-like row access."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Initializes SQLite schema if not already present."""
    with get_db_connection(db_path) as conn:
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
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        """)
        
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_activities_user ON activities(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_activities_date ON activities(activity_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_activities_group ON activities(group_id)")
        conn.commit()


def register_user(
    user_id: str,
    name: Optional[str] = None,
    group_id: str = "campus_general",
    db_path: str = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Registers or updates a user profile and group assignment."""
    init_db(db_path)
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (user_id, name, group_id)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                name = COALESCE(excluded.name, users.name),
                group_id = COALESCE(excluded.group_id, users.group_id)
        """, (user_id, name, group_id))
        conn.commit()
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

    with get_db_connection(db_path) as conn:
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
        conn.commit()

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

    with get_db_connection(db_path) as conn:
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
