"""
小黄 · 危机触发器

M-01: "假装没事" 检测 → "我们在" (30天间隔, 最多3次)
M-02: 真正的危机信号 → 立即响应 + 紧急通知
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from server.storage.database import Database
from server.utils.text_analysis import is_crisis, is_pretend_okay
from server.utils.time_utils import days_since_str, now

logger = logging.getLogger("xiaohuang.triggers.crisis")


@dataclass
class CrisisResult:
    """危机检测结果"""
    triggered: bool = False
    response_text: Optional[str] = None
    is_crisis: bool = False         # M-02: 真正的危机
    is_pretend_okay: bool = False   # M-01: 假装没事
    should_notify: bool = False     # 是否需要通知馥玥
    notify_level: str = ""          # "yellow" | "orange" | "red"
    we_are_here_count: int = 0      # "我们在"是第几次


class CrisisTriggers:
    """
    危机 / 假装没事 触发器

    这是 v2 最重要的设计。
    """

    def __init__(self, db: Database, config=None):
        self.db = db
        self.interval_days = 30
        self.max_count = 3
        if config:
            self.interval_days = getattr(config, "we_are_here_interval_days", 30)
            self.max_count = getattr(config, "we_are_here_max_count", 3)

    def check(
        self,
        user_text: str,
        today_stats: Optional[dict] = None,
    ) -> CrisisResult:
        """
        检查用户输入是否触发危机/假装没事

        优先级: M-02 危机 > M-01 假装没事

        Args:
            user_text: 用户说的话
            today_stats: 今日统计 (可选, 用于环境触发)
                {
                    "today_messages": int,
                    "avg_7d": float,
                }

        Returns:
            CrisisResult
        """
        result = CrisisResult()

        # ── M-02: 真正的危机信号（最高优先级）──────────
        if is_crisis(user_text):
            result.triggered = True
            result.is_crisis = True
            result.response_text = "嗯。我在。"
            result.should_notify = True
            result.notify_level = "red"
            logger.warning("M-02 危机信号触发! 文本: %s", user_text[:50])
            return result

        # ── M-01: 假装没事 ────────────────────────────
        is_kw_pretend = is_pretend_okay(user_text)

        # 环境触发: 今天说话量低于近 7 天平均值的 50%
        is_env_pretend = False
        if today_stats:
            avg_7d = today_stats.get("avg_7d", 0)
            today_msgs = today_stats.get("today_messages", 0)
            if avg_7d > 0 and today_msgs < avg_7d * 0.5:
                is_env_pretend = True

        if not (is_kw_pretend or is_env_pretend):
            return result  # 未触发

        # 检查频率限制
        count_str = self.db.get_trigger("we_are_here_count")
        count = int(count_str) if count_str else 0

        if count >= self.max_count:
            logger.debug("M-01: 已达到最大次数 %d，不再触发", self.max_count)
            return result

        last_str = self.db.get_trigger("we_are_here_last")
        days = days_since_str(last_str)

        if days < self.interval_days:
            logger.debug(
                "M-01: 距上次 %d 天，未满 %d 天间隔",
                days,
                self.interval_days,
            )
            return result

        # 触发！
        new_count = count + 1
        self.db.set_trigger("we_are_here_count", str(new_count))
        self.db.set_trigger("we_are_here_last", now().isoformat())

        result.triggered = True
        result.is_pretend_okay = True
        result.we_are_here_count = new_count

        # 台词由 ContextBuilder 通过注入指令让 LLM 说出
        # 这里只记录需要触发
        logger.info(
            "M-01 '假装没事'触发! 第 %d 次 (关键词=%s, 环境=%s)",
            new_count,
            is_kw_pretend,
            is_env_pretend,
        )

        return result

    def check_crisis_continuation(self, user_text: str) -> Optional[str]:
        """
        如果磊哥在危机响应后继续表达绝望

        Returns:
            后续台词，或 None
        """
        despair_keywords = [
            "不想", "没用", "算了", "不行", "不可能",
            "没办法", "放弃", "结束",
        ]
        if any(kw in user_text for kw in despair_keywords):
            return (
                "我能陪你坐着。\n"
                "但有些事我帮不了你。\n\n"
                "馥玥在。\n"
                "要不要给她打个电话？"
            )

        # 如果继续有强烈危机信号
        if is_crisis(user_text):
            return (
                "嗯。我陪你。\n\n"
                "如果你现在很难受，\n"
                "有一个电话：400-161-9995\n"
                "我陪你打。"
            )

        return None
