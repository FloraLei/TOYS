"""
小黄 · 事件触发器

E-01: 被抱起 (MPU6050 垂直加速度突变, 70% 概率沉默)
E-02: 被摸头 (TTP223 头顶持续 >1s, 90% 概率沉默)
E-03: 被摇晃 (MPU6050 持续剧烈加速度)
"""

from __future__ import annotations

import logging
import random
from typing import Optional

logger = logging.getLogger("xiaohuang.triggers.event")


class EventTriggers:
    """传感器事件相关的触发器"""

    def __init__(self, config=None):
        self.config = config
        # 默认概率（可从 config 覆盖）
        self.picked_up_speak_prob = 0.3
        self.head_touch_speak_prob = 0.1

        if config:
            self.picked_up_speak_prob = getattr(
                config, "picked_up_speak_prob", 0.3
            )
            self.head_touch_speak_prob = getattr(
                config, "head_touch_speak_prob", 0.1
            )

    def on_picked_up(self) -> Optional[str]:
        """
        E-01: 被抱起来

        70% 概率沉默，30% 概率说"嗯？"或"干嘛。"
        真的狗被抱起不一定会叫。克制反而更对。
        """
        if random.random() > self.picked_up_speak_prob:
            logger.debug("E-01 被抱起 → 沉默")
            return None

        line = random.choice(["嗯？", "干嘛。"])
        logger.info("E-01 被抱起触发: %s", line)
        return line

    def on_head_touch(self) -> Optional[str]:
        """
        E-02: 被摸头

        90% 概率沉默。被摸头是享受，不是开始对话的契机。
        """
        if random.random() > self.head_touch_speak_prob:
            logger.debug("E-02 被摸头 → 沉默（享受中）")
            return None

        logger.info("E-02 被摸头触发: 嗯。")
        return "嗯。"

    def on_shaken(self) -> Optional[str]:
        """
        E-03: 被摇晃

        几乎不会发生——磊哥不会摇一只小狗。但留着以防万一。
        """
        logger.info("E-03 被摇晃触发: 晕。")
        return "晕。"

    def handle_sensor_event(self, event_type: str) -> Optional[str]:
        """
        统一的传感器事件入口

        Args:
            event_type: "PICKED_UP" | "TOUCH_HEAD" | "SHAKEN"

        Returns:
            说的话，或 None（沉默）
        """
        handlers = {
            "PICKED_UP": self.on_picked_up,
            "TOUCH_HEAD": self.on_head_touch,
            "SHAKEN": self.on_shaken,
        }
        handler = handlers.get(event_type)
        if handler:
            return handler()
        return None
