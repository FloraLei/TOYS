"""
小黄 · 状态向量模型

为状态监测提供统一的数据结构和工厂方法。
"""

from __future__ import annotations

from datetime import datetime, date
from typing import Optional, List

from server.storage.models import DailyStatus
from server.utils.text_analysis import analyze_user_text

class StatusVectorFactory:
    """状态向量构建工厂，将原始数据转换为 DailyStatus 状态向量"""

    @staticmethod
    def create_empty(date_str: Optional[str] = None) -> DailyStatus:
        """创建一个空的每日状态"""
        ds_date = date_str or date.today().isoformat()
        return DailyStatus(
            date=ds_date,
            message_count=0,
            total_words=0,
            avg_message_length=0.0,
            negative_keywords=0,
            pretend_okay_keywords=0,
            crisis_keywords=0,
            early_silence_hour=None,
            late_active_hour=None,
            touch_count=0,
        )

    @staticmethod
    def from_raw_data(
        date_str: str,
        user_messages: List[dict | Message],
        touch_count: int = 0,
    ) -> DailyStatus:
        """
        从当天的用户消息和触摸次数生成 DailyStatus 状态向量
        
        Args:
            date_str: 日期字符串 YYYY-MM-DD
            user_messages: 用户发送的消息列表 (可以是 Message 对象或 dict)
            touch_count: 今日触摸总数
        """
        if not user_messages:
            return DailyStatus(
                date=date_str,
                message_count=0,
                total_words=0,
                avg_message_length=0.0,
                negative_keywords=0,
                pretend_okay_keywords=0,
                crisis_keywords=0,
                early_silence_hour=None,
                late_active_hour=None,
                touch_count=touch_count,
            )

        message_count = len(user_messages)
        total_words = 0
        negative_keywords = 0
        pretend_okay_keywords = 0
        crisis_keywords = 0

        # 时间范围分析
        active_hours = []

        for msg in user_messages:
            content = getattr(msg, "content", "") or msg.get("content", "")
            created_at = getattr(msg, "created_at", None) or msg.get("created_at", None)
            
            # 解析时间
            msg_hour = None
            if isinstance(created_at, datetime):
                msg_hour = created_at.hour
            elif isinstance(created_at, str):
                try:
                    dt = datetime.fromisoformat(created_at)
                    msg_hour = dt.hour
                except ValueError:
                    pass

            if msg_hour is not None:
                active_hours.append(msg_hour)

            # 文本特征分析
            analysis = analyze_user_text(content)
            total_words += analysis["word_count"]
            negative_keywords += analysis["negative_count"]
            pretend_okay_keywords += analysis["pretend_okay_count"]
            crisis_keywords += analysis["crisis_count"]

        avg_message_length = total_words / message_count if message_count > 0 else 0.0

        # 时间特征计算
        # 几点开始沉默 (最后一个活动小时 + 1, 或者如果是晚上, 看看什么时候开始不说话了)
        # 最晚活动到几点
        early_silence_hour = None
        late_active_hour = None

        if active_hours:
            late_active_hour = max(active_hours)
            # 如果有活动小时，我们可以定义沉默小时为最晚活动小时之后的那个小时
            early_silence_hour = (late_active_hour + 1) % 24

        return DailyStatus(
            date=date_str,
            message_count=message_count,
            total_words=total_words,
            avg_message_length=round(avg_message_length, 2),
            negative_keywords=negative_keywords,
            pretend_okay_keywords=pretend_okay_keywords,
            crisis_keywords=crisis_keywords,
            early_silence_hour=early_silence_hour,
            late_active_hour=late_active_hour,
            touch_count=touch_count,
        )
