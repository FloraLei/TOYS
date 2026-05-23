"""
小黄 · 对话响应触发器

S-01: 磊哥说"晚安" → "晚安。"
S-02: 磊哥说"谢谢" → "嗯。"
S-03: 磊哥说"你真好" → "嗯。" 或 "我也是。"
Q-01: 磊哥触摸但不说话 → 60秒后"在的。"
Q-02: 磊哥对话中突然停下 → 沉默
"""

from __future__ import annotations

import logging
import random
from typing import Optional

logger = logging.getLogger("xiaohuang.triggers.response")


class ResponseTriggers:
    """
    特定对话场景的简短响应

    这些不是由 LLM 生成的——而是硬编码的固定回复。
    因为这些场景的回复必须是精确的、克制的、不能有任何偏差。
    """

    # 精确匹配的输入 → 固定回复（绕过 LLM）
    EXACT_RESPONSES = {
        "晚安": "晚安。",
        "谢谢": "嗯。",
        "谢谢你": "嗯。",
        "谢了": "嗯。",
    }

    # 模糊匹配（输入中包含 → 固定回复）
    FUZZY_RESPONSES = [
        (["你真好", "你陪我真好", "有你真好"], ["嗯。", "我也是。"]),
        (["你是AI吗", "你是ai吗", "你是机器人吗"], ["我是只狗。"]),
        (["你陪我多久了", "陪了我多久", "多长时间了"], ["不记得了。"]),
        (["为什么你话这么少", "你怎么不说话"], ["我是只狗。"]),
    ]

    def check(self, user_text: str) -> Optional[str]:
        """
        检查是否有精确/模糊匹配的固定回复

        Args:
            user_text: 用户说的话（已去除首尾空格）

        Returns:
            固定回复，或 None（需要走 LLM）
        """
        text = user_text.strip()

        # 精确匹配
        if text in self.EXACT_RESPONSES:
            response = self.EXACT_RESPONSES[text]
            logger.info("精确匹配触发: '%s' → '%s'", text, response)
            return response

        # 模糊匹配
        for patterns, responses in self.FUZZY_RESPONSES:
            if any(p in text for p in patterns):
                response = random.choice(responses)
                logger.info("模糊匹配触发: '%s' → '%s'", text, response)
                return response

        return None
