"""
小黄 · 状态监测器

计算并评估磊哥的状态向量，检测长期负面趋势，并触发分级预警通知。
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Optional, Tuple

from server.config import MonitorConfig
from server.storage.database import Database
from server.storage.models import DailyStatus, NotificationRecord
from server.utils.time_utils import parse_datetime, days_since

logger = logging.getLogger("xiaohuang.monitor")


class StatusMonitor:
    """
    状态监测器 - 磊哥精神状态的无形守护者
    
    职责：
    1. 根据近期的 DailyStatus 向量计算状态趋势。
    2. 检测是否满足黄色、橙色或红色预警的触发条件。
    3. 结合通知冷却期，决定是否触发对应的通知。
    """

    def __init__(self, db: Database, config: MonitorConfig):
        self.db = db
        self.config = config

    def evaluate_status(self, today_date_str: Optional[str] = None) -> Tuple[str, str]:
        """
        评估今日及近期的状态，返回决策：(alert_level, reason)
        
        alert_level 可以是: "none" | "yellow" | "orange" | "red"
        """
        target_date = today_date_str or date.today().isoformat()
        
        # 1. 获取今日状态向量
        today_status = self.db.get_daily_status(target_date)
        if not today_status:
            logger.debug("日期 %s 无状态向量，不触发任何预警", target_date)
            return "none", "没有今日状态向量"

        # ── 🔴 红色预警：今日包含危机关键词（最优先） ──────────────────────
        if today_status.crisis_keywords > 0:
            if not self._is_in_cooldown("red"):
                return "red", f"今日触发危机关键词（计数：{today_status.crisis_keywords}）"
            else:
                logger.info("已触发红警条件，但处于冷却期")

        # ── 获取历史背景数据（用于橙黄警报计算） ──────────────────────
        # 读取最近 30 天的状态向量（计算基准值）
        history_30d = self.db.get_daily_status_range(30, before_date=target_date)
        if not history_30d:
            return "none", "历史数据不足，无法评估橙黄警报"

        # ── 🟠 橙色预警：连续 14 天异常 OR 负面词密集 ──────────────────────
        is_orange, orange_reason = self._check_orange_alert(history_30d)
        if is_orange:
            if not self._is_in_cooldown("orange"):
                return "orange", orange_reason
            else:
                logger.info("已触发橙警条件，但处于冷却期")

        # ── 🟡 黄色预警：连续 7 天"假装没事" ──────────────────────
        is_yellow, yellow_reason = self._check_yellow_alert(history_30d)
        if is_yellow:
            if not self._is_in_cooldown("yellow"):
                return "yellow", yellow_reason
            else:
                logger.info("已触发黄警条件，但处于冷却期")

        return "none", "状态正常或处于警报冷却期"

    def _is_in_cooldown(self, level: str) -> bool:
        """检查指定级别的警报是否处于冷却期"""
        last_notif = self.db.get_last_notification(level)
        if not last_notif:
            return False

        days = days_since(last_notif.sent_at)
        
        if level == "red":
            cooldown = self.config.red_cooldown_days
        elif level == "orange":
            cooldown = self.config.orange_cooldown_days
        elif level == "yellow":
            cooldown = self.config.yellow_cooldown_days
        else:
            cooldown = 30

        in_cooldown = days < cooldown
        if in_cooldown:
            logger.info("警报级别 [%s] 处于冷却期（上次发送在 %d 天前，冷却期 %d 天）", level, days, cooldown)
        return in_cooldown

    def _check_orange_alert(self, history: list[DailyStatus]) -> Tuple[bool, str]:
        """
        检查橙警条件：
        1. 负面词密集（最近 7 天内负面词总数 > 15）
        2. 连续 14 天异常（消息量或每句句长大幅下跌，或者负面情绪高）
        """
        # 1. 负面词密集检查（最近 7 天）
        recent_7d = history[-7:]
        total_negative_7d = sum(day.negative_keywords for day in recent_7d)
        if total_negative_7d > 15:
            return True, f"最近 7 天负面词密集（共 {total_negative_7d} 个，阈值 15）"

        # 2. 连续 14 天异常检查
        if len(history) < 14:
            return False, "历史数据少于 14 天，无法检查连续异常"

        # 计算 30 天基准值（排除近 14 天以防止新低常态化）
        baseline_days = history[:-14]
        if not baseline_days:
            # 如果一共只有 14 天，就把全部拿来算基准
            baseline_days = history

        avg_msg_count_baseline = sum(d.message_count for d in baseline_days) / len(baseline_days)
        avg_len_baseline = sum(d.avg_message_length for d in baseline_days) / len(baseline_days)

        # 检查最后的连续 14 天
        recent_14d = history[-14:]
        abnormal_days = 0
        for day in recent_14d:
            is_abnormal = False
            # 只有当今天有对话时，或者虽然没对话但以前有，我们判定异常
            if day.message_count > 0:
                # 消息量暴跌
                if day.message_count < avg_msg_count_baseline * self.config.message_count_drop_ratio:
                    is_abnormal = True
                # 句长暴跌（说明磊哥不想说话，回答简短）
                elif day.avg_message_length < avg_len_baseline * self.config.message_length_drop_ratio:
                    is_abnormal = True
                # 负面情绪多
                elif day.negative_keywords >= 3:
                    is_abnormal = True
            else:
                # 完全不说话也可能是一种异常（如果基准不为0）
                if avg_msg_count_baseline > 2.0:
                    is_abnormal = True

            if is_abnormal:
                abnormal_days += 1

        # 14天中至少有 12 天异常（容忍2天正常波动）
        if abnormal_days >= 12:
            return True, f"连续 14 天内有 {abnormal_days} 天处于状态异常（活跃度或长句显著降低）"

        return False, ""

    def _check_yellow_alert(self, history: list[DailyStatus]) -> Tuple[bool, str]:
        """
        检查黄警条件：
        连续 7 天中，有至少 5 天触发了 "假装没事" 关键词
        """
        if len(history) < 7:
            return False, "历史数据少于 7 天，无法检查黄警"

        recent_7d = history[-7:]
        pretend_days = sum(1 for d in recent_7d if d.pretend_okay_keywords > 0)
        
        if pretend_days >= 5:
            return True, f"最近 7 天内有 {pretend_days} 天触发了 '假装没事' 情绪"

        return False, ""
