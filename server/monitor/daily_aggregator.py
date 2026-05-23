"""
小黄 · 每日状态聚合器

在每天凌晨 4 点（或由定时任务触发）运行，
将昨天的原始消息与传感器数据聚合，生成抽象的 DailyStatus 状态向量。
并触发状态评定与通知流程。
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Optional

from server.storage.database import Database
from server.storage.models import DailyStatus, Message
from server.monitor.status_vector import StatusVectorFactory
from server.monitor.status_monitor import StatusMonitor

logger = logging.getLogger("xiaohuang.monitor.aggregator")


class DailyAggregator:
    """
    每日状态聚合器
    
    职责：
    1. 提取指定日期的所有用户消息。
    2. 从数据库读取当天已有的 DailyStatus（主要是获取当天累计的触摸次数）。
    3. 调用 StatusVectorFactory 聚合生成完整的 DailyStatus。
    4. 将聚合结果写回数据库。
    5. 调用 StatusMonitor 评估状态，决定是否需要向通知系统发出预警。
    """

    def __init__(self, db: Database, status_monitor: StatusMonitor):
        self.db = db
        self.monitor = status_monitor

    def aggregate_day(self, date_str: str) -> DailyStatus:
        """
        聚合指定日期的状态向量
        
        Args:
            date_str: 日期字符串 YYYY-MM-DD
        """
        logger.info("开始聚合日期 %s 的状态数据", date_str)

        # 1. 查询该日期的所有用户消息
        # 消息时间以 ISO 格式存储 YYYY-MM-DDTHH:MM:SS...
        sql = (
            "SELECT * FROM messages WHERE role = 'user' "
            "AND created_at LIKE ? ORDER BY created_at"
        )
        like_pattern = f"{date_str}%"
        
        rows = self.db.conn.execute(sql, (like_pattern,)).fetchall()
        user_messages = [
            Message(
                id=row["id"],
                session_id=row["session_id"],
                role=row["role"],
                content=row["content"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

        # 2. 查询已有状态（主要是为了提取累计的 touch_count 触摸次数）
        existing_status = self.db.get_daily_status(date_str)
        touch_count = existing_status.touch_count if existing_status else 0

        # 3. 聚合数据生成新的状态向量
        status_vector = StatusVectorFactory.from_raw_data(
            date_str=date_str,
            user_messages=user_messages,
            touch_count=touch_count,
        )

        # 4. 写入/更新数据库
        self.db.upsert_daily_status(status_vector)
        logger.info(
            "日期 %s 聚合完成: 消息 %d 条, 总字数 %d, 平均长度 %.1f, 摸头 %d 次",
            date_str,
            status_vector.message_count,
            status_vector.total_words,
            status_vector.avg_message_length,
            status_vector.touch_count,
        )

        return status_vector

    def aggregate_yesterday_and_evaluate(self) -> Tuple[DailyStatus, str, str]:
        """
        聚合昨天的状态，并评估是否需要发出预警通知
        """
        yesterday_str = (date.today() - timedelta(days=1)).isoformat()
        
        # 1. 聚合昨日数据
        status = self.aggregate_day(yesterday_str)

        # 2. 评估状态
        alert_level, reason = self.monitor.evaluate_status(yesterday_str)
        logger.info("昨日状态评估结果: 级别 [%s], 原因: %s", alert_level, reason)

        return status, alert_level, reason
