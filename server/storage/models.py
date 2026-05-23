"""
小黄 · 数据模型定义

SQLite 表结构和 Python dataclass 映射。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Optional


# ── Python 数据模型 ──────────────────────────────────────

@dataclass
class Session:
    """一次对话会话"""
    id: Optional[int] = None
    started_at: datetime = field(default_factory=datetime.now)
    ended_at: Optional[datetime] = None
    message_count: int = 0


@dataclass
class Message:
    """单条对话消息"""
    id: Optional[int] = None
    session_id: int = 0
    role: str = ""          # "user" | "assistant"
    content: str = ""
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class DailyStatus:
    """每日状态向量 —— 抽象指标，不含对话内容"""
    date: str = ""                      # YYYY-MM-DD
    message_count: int = 0              # 今日对话总条数
    total_words: int = 0                # 今日总字数
    avg_message_length: float = 0.0     # 平均每句长度
    negative_keywords: int = 0          # 负面词计数
    pretend_okay_keywords: int = 0      # "假装没事"词计数
    crisis_keywords: int = 0            # 危机关键词计数
    early_silence_hour: Optional[int] = None   # 几点开始沉默
    late_active_hour: Optional[int] = None     # 最晚活动到几点
    touch_count: int = 0                # 今日触摸次数


@dataclass
class TriggerState:
    """触发器持久化状态"""
    key: str = ""
    value: str = ""
    updated_at: datetime = field(default_factory=datetime.now)


@dataclass
class NotificationRecord:
    """通知发送记录"""
    id: Optional[int] = None
    level: str = ""         # "yellow" | "orange" | "red"
    sent_at: datetime = field(default_factory=datetime.now)
    channel: str = ""       # "serverchan" | "sms" | "email"
    success: bool = True


# ── 建表 SQL ─────────────────────────────────────────────

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      DATETIME NOT NULL,
    ended_at        DATETIME,
    message_count   INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER REFERENCES sessions(id),
    role            TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    content         TEXT NOT NULL,
    created_at      DATETIME NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_status (
    date                    TEXT PRIMARY KEY,
    message_count           INTEGER DEFAULT 0,
    total_words             INTEGER DEFAULT 0,
    avg_message_length      REAL DEFAULT 0,
    negative_keywords       INTEGER DEFAULT 0,
    pretend_okay_keywords   INTEGER DEFAULT 0,
    crisis_keywords         INTEGER DEFAULT 0,
    early_silence_hour      INTEGER,
    late_active_hour        INTEGER,
    touch_count             INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS trigger_state (
    key             TEXT PRIMARY KEY,
    value           TEXT NOT NULL,
    updated_at      DATETIME NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    level           TEXT NOT NULL CHECK(level IN ('yellow', 'orange', 'red')),
    sent_at         DATETIME NOT NULL,
    channel         TEXT NOT NULL,
    success         BOOLEAN DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);
CREATE INDEX IF NOT EXISTS idx_daily_status_date ON daily_status(date);
CREATE INDEX IF NOT EXISTS idx_notifications_level ON notifications(level, sent_at);
"""

# 触发器状态的预置 key
TRIGGER_STATE_KEYS = [
    "last_morning_greet",       # 上次早安日期
    "last_night_warn",          # 上次深夜提醒日期
    "last_silence_response",    # 上次静默响应时间
    "we_are_here_count",        # "我们在"已说次数 (0-3)
    "we_are_here_last",         # 上次说"我们在"的时间
]
