"""
小黄 · SQLite 数据库操作封装

提供会话/消息/状态/触发器/通知的 CRUD 操作。
线程安全，使用 aiosqlite 支持异步调用。
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Optional

from server.storage.models import (
    SCHEMA_SQL,
    TRIGGER_STATE_KEYS,
    Session,
    Message,
    DailyStatus,
    TriggerState,
    NotificationRecord,
)

logger = logging.getLogger("xiaohuang.db")


class Database:
    """SQLite 数据库封装（同步版，后续可用 aiosqlite 包装）"""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()
        logger.info("数据库已初始化: %s", db_path)

    def _init_schema(self):
        """建表 + 初始化触发器状态"""
        self.conn.executescript(SCHEMA_SQL)

        now = datetime.now().isoformat()
        for key in TRIGGER_STATE_KEYS:
            self.conn.execute(
                "INSERT OR IGNORE INTO trigger_state (key, value, updated_at) "
                "VALUES (?, ?, ?)",
                (key, "", now),
            )
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ── Sessions ──────────────────────────────────────────

    def create_session(self) -> Session:
        now = datetime.now()
        cur = self.conn.execute(
            "INSERT INTO sessions (started_at, message_count) VALUES (?, 0)",
            (now.isoformat(),),
        )
        self.conn.commit()
        return Session(id=cur.lastrowid, started_at=now, message_count=0)

    def end_session(self, session_id: int):
        now = datetime.now()
        self.conn.execute(
            "UPDATE sessions SET ended_at = ? WHERE id = ?",
            (now.isoformat(), session_id),
        )
        self.conn.commit()

    def get_active_session(self) -> Optional[Session]:
        row = self.conn.execute(
            "SELECT * FROM sessions WHERE ended_at IS NULL "
            "ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        if row:
            return Session(
                id=row["id"],
                started_at=datetime.fromisoformat(row["started_at"]),
                ended_at=None,
                message_count=row["message_count"],
            )
        return None

    # ── Messages ──────────────────────────────────────────

    def add_message(self, session_id: int, role: str, content: str) -> Message:
        now = datetime.now()
        cur = self.conn.execute(
            "INSERT INTO messages (session_id, role, content, created_at) "
            "VALUES (?, ?, ?, ?)",
            (session_id, role, content, now.isoformat()),
        )
        self.conn.execute(
            "UPDATE sessions SET message_count = message_count + 1 WHERE id = ?",
            (session_id,),
        )
        self.conn.commit()
        return Message(
            id=cur.lastrowid,
            session_id=session_id,
            role=role,
            content=content,
            created_at=now,
        )

    def get_recent_messages(self, session_id: int, limit: int = 10) -> list[Message]:
        rows = self.conn.execute(
            "SELECT * FROM messages WHERE session_id = ? "
            "ORDER BY created_at DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
        messages = [
            Message(
                id=row["id"],
                session_id=row["session_id"],
                role=row["role"],
                content=row["content"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]
        return list(reversed(messages))  # 按时间正序

    def get_session_messages(self, session_id: int) -> list[Message]:
        """获取某次会话的全部消息（用于事实提取）"""
        rows = self.conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at",
            (session_id,),
        ).fetchall()
        return [
            Message(
                id=row["id"],
                session_id=row["session_id"],
                role=row["role"],
                content=row["content"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    # ── Daily Status ──────────────────────────────────────

    def upsert_daily_status(self, status: DailyStatus):
        self.conn.execute(
            """
            INSERT INTO daily_status
                (date, message_count, total_words, avg_message_length,
                 negative_keywords, pretend_okay_keywords, crisis_keywords,
                 early_silence_hour, late_active_hour, touch_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                message_count = excluded.message_count,
                total_words = excluded.total_words,
                avg_message_length = excluded.avg_message_length,
                negative_keywords = excluded.negative_keywords,
                pretend_okay_keywords = excluded.pretend_okay_keywords,
                crisis_keywords = excluded.crisis_keywords,
                early_silence_hour = excluded.early_silence_hour,
                late_active_hour = excluded.late_active_hour,
                touch_count = excluded.touch_count
            """,
            (
                status.date,
                status.message_count,
                status.total_words,
                status.avg_message_length,
                status.negative_keywords,
                status.pretend_okay_keywords,
                status.crisis_keywords,
                status.early_silence_hour,
                status.late_active_hour,
                status.touch_count,
            ),
        )
        self.conn.commit()

    def get_daily_status(self, date_str: str) -> Optional[DailyStatus]:
        row = self.conn.execute(
            "SELECT * FROM daily_status WHERE date = ?", (date_str,)
        ).fetchone()
        if row:
            return DailyStatus(**dict(row))
        return None

    def get_daily_status_range(
        self, days: int, before_date: Optional[str] = None
    ) -> list[DailyStatus]:
        """获取最近 N 天的状态向量"""
        if before_date is None:
            before_date = date.today().isoformat()
        start = (
            date.fromisoformat(before_date) - timedelta(days=days)
        ).isoformat()
        rows = self.conn.execute(
            "SELECT * FROM daily_status WHERE date >= ? AND date <= ? "
            "ORDER BY date",
            (start, before_date),
        ).fetchall()
        return [DailyStatus(**dict(row)) for row in rows]

    # ── Trigger State ─────────────────────────────────────

    def get_trigger(self, key: str) -> str:
        row = self.conn.execute(
            "SELECT value FROM trigger_state WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else ""

    def set_trigger(self, key: str, value: str):
        now = datetime.now().isoformat()
        self.conn.execute(
            "INSERT INTO trigger_state (key, value, updated_at) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (key, value, now),
        )
        self.conn.commit()

    # ── Notifications ─────────────────────────────────────

    def add_notification(self, record: NotificationRecord):
        self.conn.execute(
            "INSERT INTO notifications (level, sent_at, channel, success) "
            "VALUES (?, ?, ?, ?)",
            (
                record.level,
                record.sent_at.isoformat(),
                record.channel,
                record.success,
            ),
        )
        self.conn.commit()

    def get_last_notification(self, level: str) -> Optional[NotificationRecord]:
        row = self.conn.execute(
            "SELECT * FROM notifications WHERE level = ? AND success = 1 "
            "ORDER BY sent_at DESC LIMIT 1",
            (level,),
        ).fetchone()
        if row:
            return NotificationRecord(
                id=row["id"],
                level=row["level"],
                sent_at=datetime.fromisoformat(row["sent_at"]),
                channel=row["channel"],
                success=bool(row["success"]),
            )
        return None

    # ── 统计辅助 ──────────────────────────────────────────

    def get_today_user_messages(self) -> list[Message]:
        """获取今天所有用户消息（用于实时统计）"""
        today = date.today().isoformat()
        rows = self.conn.execute(
            "SELECT * FROM messages WHERE role = 'user' "
            "AND created_at >= ? ORDER BY created_at",
            (today,),
        ).fetchall()
        return [
            Message(
                id=row["id"],
                session_id=row["session_id"],
                role=row["role"],
                content=row["content"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def get_last_user_message_time(self) -> Optional[datetime]:
        """获取用户最后一条消息的时间"""
        row = self.conn.execute(
            "SELECT created_at FROM messages WHERE role = 'user' "
            "ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row:
            return datetime.fromisoformat(row["created_at"])
        return None
