"""
小黄 · 时间触发器

T-01: 早安 (6:00-10:00, 每天最多1次)
T-02: 深夜提醒 (23:00后, 当晚最后一句)
T-03: 长时间沉默后重新出现 (3小时无声音/触摸)
"""

from __future__ import annotations

import logging
import random
from typing import Optional

from server.storage.database import Database
from server.utils.time_utils import (
    is_morning,
    is_late_night,
    hours_since,
    same_day,
    today,
    now,
    parse_datetime,
)

logger = logging.getLogger("xiaohuang.triggers.time")


class TimeTriggers:
    """时间相关的主动开口触发器"""

    def __init__(self, db: Database, config=None):
        self.db = db
        self.config = config

    def check_morning(self) -> Optional[str]:
        """
        T-01: 早安

        条件：6:00-10:00 之间 + 今天还没问过
        """
        if not is_morning():
            return None

        last = self.db.get_trigger("last_morning_greet")
        if last == today():
            return None  # 今天已经问过了

        # 触发！
        self.db.set_trigger("last_morning_greet", today())
        line = random.choice(["嗯，早。", "你来啦。", "嗯。"])
        logger.info("T-01 早安触发: %s", line)
        return line

    def check_late_night(self, is_last_message: bool = False) -> Optional[str]:
        """
        T-02: 深夜提醒

        条件：23:00 之后 + 磊哥还在说话 + 当晚没说过 + 只在最后一句时说
        """
        if not is_late_night():
            return None

        if not is_last_message:
            return None  # 只在对话末尾说

        last = self.db.get_trigger("last_night_warn")
        if last == today():
            return None  # 今晚已经说过了

        # 触发！
        self.db.set_trigger("last_night_warn", today())
        logger.info("T-02 深夜提醒触发: 你睡吧。")
        return "你睡吧。"

    def check_long_silence(self) -> Optional[str]:
        """
        T-03: 长时间沉默后重新出现

        条件：麦克风超过 3 小时无声音/触摸 + 磊哥重新出现
        """
        last_msg_time = self.db.get_last_user_message_time()
        hours = hours_since(last_msg_time)

        if hours < 3:
            return None  # 还没到 3 小时

        # 检查上次静默响应时间（每 3 小时最多触发一次）
        last_response = self.db.get_trigger("last_silence_response")
        last_dt = parse_datetime(last_response)
        if last_dt and hours_since(last_dt) < 3:
            return None

        # 触发！
        self.db.set_trigger("last_silence_response", now().isoformat())
        line = random.choice(["嗯。", "你回来啦。", "在的。"])
        logger.info("T-03 长时间沉默触发: %s", line)
        return line
