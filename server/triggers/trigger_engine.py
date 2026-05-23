"""
小黄 · 触发器引擎总控

按优先级依次检查所有触发器，返回最高优先级的结果。

优先级（高 → 低）:
1. M-02 危机信号
2. M-01 假装没事
3. 固定回复（晚安/谢谢等）
4. T-02 深夜对话
5. T-01 早安
6. T-03 久未互动后回来
7. E-01/E-02/E-03 传感器事件
8. (无触发) → 走 LLM 正常对话
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from server.storage.database import Database
from server.triggers.time_triggers import TimeTriggers
from server.triggers.event_triggers import EventTriggers
from server.triggers.crisis_triggers import CrisisTriggers, CrisisResult
from server.triggers.response_triggers import ResponseTriggers

logger = logging.getLogger("xiaohuang.triggers")


@dataclass
class TriggerResult:
    """触发器检查结果"""
    source: str = "none"            # 触发来源
    response_text: Optional[str] = None   # 直接回复（绕过 LLM）
    use_llm: bool = True            # 是否需要调用 LLM
    crisis_result: Optional[CrisisResult] = None  # 危机检测详情
    we_are_here_count: Optional[int] = None  # "我们在"次数（给 context_builder 用）
    is_crisis_mode: bool = False    # 是否进入危机模式


class TriggerEngine:
    """触发器引擎总控"""

    def __init__(self, db: Database, config=None):
        self.db = db
        self.time = TimeTriggers(db, config)
        self.event = EventTriggers(config)
        self.crisis = CrisisTriggers(db, config)
        self.response = ResponseTriggers()

    def check_text_input(
        self,
        user_text: str,
        today_stats: Optional[dict] = None,
        is_last_message: bool = False,
    ) -> TriggerResult:
        """
        检查文本输入的所有触发器

        Args:
            user_text: 用户说的话
            today_stats: 今日统计 (用于环境触发)
            is_last_message: 是否是本轮对话的最后一条（用于深夜提醒）

        Returns:
            TriggerResult
        """
        result = TriggerResult()

        # 1. 最高优先级: 危机检测
        crisis = self.crisis.check(user_text, today_stats)
        if crisis.triggered:
            result.source = "M-02" if crisis.is_crisis else "M-01"
            result.crisis_result = crisis
            result.is_crisis_mode = crisis.is_crisis

            if crisis.is_crisis:
                # M-02: 直接回复，不走 LLM
                result.response_text = crisis.response_text
                result.use_llm = False
            else:
                # M-01: 走 LLM，但注入"我们在"指令
                result.we_are_here_count = crisis.we_are_here_count
                result.use_llm = True

            return result

        # 2. 固定回复检查
        fixed = self.response.check(user_text)
        if fixed:
            result.source = "fixed_response"
            result.response_text = fixed
            result.use_llm = False
            return result

        # 3. 深夜提醒（附加在 LLM 回复后面）
        #    注意: 这个不替代 LLM 回复，而是在之后追加
        night = self.time.check_late_night(is_last_message)
        if night:
            # 让 LLM 正常回复，但标记一下需要追加
            result.source = "T-02"
            # 追加逻辑由 conversation.py 处理

        # 4. 默认: 走 LLM
        result.use_llm = True
        return result

    def check_presence(self) -> TriggerResult:
        """
        检查存在性触发器（用户重新出现时）

        用于 T-01 早安 和 T-03 长时间沉默后
        """
        result = TriggerResult()

        # 早安
        morning = self.time.check_morning()
        if morning:
            result.source = "T-01"
            result.response_text = morning
            result.use_llm = False
            return result

        # 长时间沉默后回来
        silence = self.time.check_long_silence()
        if silence:
            result.source = "T-03"
            result.response_text = silence
            result.use_llm = False
            return result

        return result

    def check_sensor_event(self, event_type: str) -> TriggerResult:
        """
        处理传感器事件

        Args:
            event_type: "PICKED_UP" | "TOUCH_HEAD" | "SHAKEN"
        """
        result = TriggerResult()
        response = self.event.handle_sensor_event(event_type)

        if response:
            result.source = f"E-{event_type}"
            result.response_text = response
            result.use_llm = False
        else:
            # 沉默——不做任何事
            result.source = f"E-{event_type}-silent"
            result.use_llm = False

        return result
