import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography.fernet import Fernet

from forge_agent.config.settings import settings

DB_PATH = settings.workspace_dir / "forge_agent.db"


class Database:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self._init_cipher()
        self.init_db()

    def _init_cipher(self) -> None:
        cipher: Optional[Fernet] = None
        key = settings.encryption_key
        if key:
            try:
                # Validate key length and format
                cipher = Fernet(key.encode())
            except Exception as e:
                print(f"Warning: Invalid encryption key provided: {e}. Falling back to cleartext.")
        if cipher is None:
            # Fallback to ephemeral Fernet key for session-only safety if not provided
            ephemeral_key = Fernet.generate_key()
            cipher = Fernet(ephemeral_key)
            print(
                "Warning: using an ephemeral database encryption key. "
                "Data will not persist across restarts."
            )
        self.cipher: Fernet = cipher

    def encrypt(self, data: str) -> str:
        if not data:
            return ""
        try:
            return self.cipher.encrypt(data.encode("utf-8")).decode("utf-8")
        except Exception:
            return data

    def decrypt(self, encrypted_data: str) -> str:
        if not encrypted_data:
            return ""
        try:
            return self.cipher.decrypt(encrypted_data.encode("utf-8")).decode("utf-8")
        except Exception:
            return encrypted_data

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        with self.get_connection() as conn:
            conn.execute("PRAGMA foreign_keys = ON;")

            # Tasks table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    prompt TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
            """)

            # Steps table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS steps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    step_index INTEGER NOT NULL,
                    action_name TEXT NOT NULL,
                    arguments TEXT NOT NULL,
                    description TEXT,
                    status TEXT NOT NULL,
                    pre_screenshot_path TEXT,
                    post_screenshot_path TEXT,
                    output TEXT,
                    error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks (id) ON DELETE CASCADE
                );
            """)

            # Approvals table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS approvals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    step_index INTEGER NOT NULL,
                    action_name TEXT NOT NULL,
                    arguments_hash TEXT NOT NULL,
                    screenshot_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks (id) ON DELETE CASCADE
                );
            """)
            # Add description column if missing (for backward compatibility migration)
            try:
                conn.execute("ALTER TABLE steps ADD COLUMN description TEXT;")
            except sqlite3.OperationalError:
                pass
            conn.commit()

    # Tasks API
    def create_task(self, task_id: str, prompt: str) -> Dict[str, Any]:
        encrypted_prompt = self.encrypt(prompt)
        now = time.time()
        with self.get_connection() as conn:
            conn.execute(
                "INSERT INTO tasks (id, prompt, state, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (task_id, encrypted_prompt, "queued", now, now),
            )
            conn.commit()
        return {
            "id": task_id,
            "prompt": prompt,
            "state": "queued",
            "created_at": now,
            "updated_at": now,
        }

    def update_task_state(self, task_id: str, state: str) -> None:
        now = time.time()
        with self.get_connection() as conn:
            conn.execute(
                "UPDATE tasks SET state = ?, updated_at = ? WHERE id = ?", (state, now, task_id)
            )
            conn.commit()

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self.get_connection() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row:
                return {
                    "id": row["id"],
                    "prompt": self.decrypt(row["prompt"]),
                    "state": row["state"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
        return None

    def get_all_tasks(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
            return [
                {
                    "id": row["id"],
                    "prompt": self.decrypt(row["prompt"]),
                    "state": row["state"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                for row in rows
            ]

    def create_step(
        self,
        task_id: str,
        step_index: int,
        action_name: str,
        arguments: str,
        description: str = "",
    ) -> int:
        encrypted_args = self.encrypt(arguments)
        now = time.time()
        with self.get_connection() as conn:
            cursor = conn.execute(
                """INSERT INTO steps
                   (task_id, step_index, action_name, arguments, description,
                    status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task_id,
                    step_index,
                    action_name,
                    encrypted_args,
                    description,
                    "pending",
                    now,
                    now,
                ),
            )
            conn.commit()
            if cursor.lastrowid is None:
                raise RuntimeError("Failed to create task step.")
            return cursor.lastrowid

    def update_step(
        self,
        task_id: str,
        step_index: int,
        status: str,
        pre_screenshot_path: Optional[str] = None,
        post_screenshot_path: Optional[str] = None,
        output: Optional[str] = None,
        error: Optional[str] = None,
    ) -> None:
        now = time.time()
        updates = ["status = ?", "updated_at = ?"]
        params = [status, now]

        if pre_screenshot_path is not None:
            updates.append("pre_screenshot_path = ?")
            params.append(pre_screenshot_path)
        if post_screenshot_path is not None:
            updates.append("post_screenshot_path = ?")
            params.append(post_screenshot_path)
        if output is not None:
            updates.append("output = ?")
            params.append(self.encrypt(output))
        if error is not None:
            updates.append("error = ?")
            params.append(self.encrypt(error))

        params.extend([task_id, step_index])

        query = f"UPDATE steps SET {', '.join(updates)} WHERE task_id = ? AND step_index = ?"
        with self.get_connection() as conn:
            conn.execute(query, tuple(params))
            conn.commit()

    def get_steps(self, task_id: str) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM steps WHERE task_id = ? ORDER BY step_index ASC", (task_id,)
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "task_id": row["task_id"],
                    "step_index": row["step_index"],
                    "action_name": row["action_name"],
                    "arguments": self.decrypt(row["arguments"]),
                    "description": row["description"] or "",
                    "status": row["status"],
                    "pre_screenshot_path": row["pre_screenshot_path"],
                    "post_screenshot_path": row["post_screenshot_path"],
                    "output": self.decrypt(row["output"]),
                    "error": self.decrypt(row["error"]),
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                for row in rows
            ]

    # Approvals API
    def create_approval_request(
        self,
        task_id: str,
        step_index: int,
        action_name: str,
        arguments_hash: str,
        screenshot_hash: str,
    ) -> int:
        now = time.time()
        expires_at = now + settings.approval_timeout_seconds
        with self.get_connection() as conn:
            cursor = conn.execute(
                """INSERT INTO approvals
                   (task_id, step_index, action_name, arguments_hash, screenshot_hash, status,
                    expires_at, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task_id,
                    step_index,
                    action_name,
                    arguments_hash,
                    screenshot_hash,
                    "pending",
                    expires_at,
                    now,
                ),
            )
            conn.commit()
            if cursor.lastrowid is None:
                raise RuntimeError("Failed to create approval request.")
            return cursor.lastrowid

    def update_approval_status(self, task_id: str, step_index: int, status: str) -> bool:
        now = time.time()
        with self.get_connection() as conn:
            cursor = conn.execute(
                """UPDATE approvals SET status = ?
                   WHERE task_id = ? AND step_index = ?
                     AND status = 'pending' AND expires_at >= ?""",
                (status, task_id, step_index, now),
            )
            conn.commit()
            return bool(cursor.rowcount == 1)

    def get_latest_approval(self, task_id: str, step_index: int) -> Optional[Dict[str, Any]]:
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE task_id = ? AND step_index = ? "
                "ORDER BY id DESC LIMIT 1",
                (task_id, step_index),
            ).fetchone()
            return dict(row) if row else None

    def get_pending_approval(self, task_id: str) -> Optional[Dict[str, Any]]:
        now = time.time()
        # Automatically mark expired approvals
        with self.get_connection() as conn:
            conn.execute(
                "UPDATE approvals SET status = 'expired' "
                "WHERE status = 'pending' AND expires_at < ?",
                (now,),
            )
            conn.commit()

            row = conn.execute(
                "SELECT * FROM approvals WHERE task_id = ? AND status = 'pending'", (task_id,)
            ).fetchone()
            if row:
                return dict(row)
        return None

    # Retention limits & Cleanup
    def enforce_retention(self) -> None:
        now = time.time()
        log_retention_sec = settings.max_log_age_days * 86400
        screenshot_retention_sec = settings.max_screenshots_age_days * 86400

        # 1. Purge older steps and tasks
        with self.get_connection() as conn:
            # Select screenshot paths to delete
            rows = conn.execute(
                "SELECT pre_screenshot_path, post_screenshot_path FROM steps WHERE created_at < ?",
                (now - screenshot_retention_sec,),
            ).fetchall()

            for row in rows:
                for col in ["pre_screenshot_path", "post_screenshot_path"]:
                    path_str = row[col]
                    if path_str and os.path.exists(path_str):
                        try:
                            os.remove(path_str)
                        except Exception as e:
                            print(f"Error removing screenshot file {path_str}: {e}")

            # Clean up db records
            conn.execute("DELETE FROM tasks WHERE created_at < ?", (now - log_retention_sec,))
            conn.commit()


# Single database instance
db = Database()
