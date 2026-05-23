"""
小黄 · 上下文构建器

负责把 System Prompt + 短期记忆 + 可能的检索记忆
拼装成发给 LLM 的 messages 列表。
"""

from __future__ import annotations

import logging
from typing import Optional

from server.core.system_prompt import (
    build_system_prompt,
    build_crisis_instruction,
    build_we_are_here_instruction,
)
from server.storage.models import Message

logger = logging.getLogger("xiaohuang.context")


class ContextBuilder:
    """构建 LLM 调用的 messages 列表"""

    def __init__(
        self,
        owner_name: str = "磊哥",
        friend_name: str = "馥玥",
        max_history_rounds: int = 10,
    ):
        self.owner_name = owner_name
        self.friend_name = friend_name
        self.max_history_rounds = max_history_rounds
        self._base_prompt = build_system_prompt(owner_name, friend_name)

    def build(
        self,
        user_text: str,
        history: list[Message],
        retrieved_facts: Optional[list[str]] = None,
        crisis_mode: bool = False,
        we_are_here_count: Optional[int] = None,
    ) -> list[dict]:
        """
        构建完整的 messages 列表

        Args:
            user_text: 用户当前说的话
            history: 近期对话历史 (已按时间正序)
            retrieved_facts: 被动检索到的记忆 (可选)
            crisis_mode: 是否处于危机模式
            we_are_here_count: 如果触发"我们在"，传入当前是第几次 (1-3)

        Returns:
            [{"role": "system"|"user"|"assistant", "content": "..."}]
        """
        messages = []

        # 1. System Prompt
        system_text = self._base_prompt

        # 2. 注入检索到的记忆（如果有）
        if retrieved_facts:
            facts_text = "\n".join(f"- {f}" for f in retrieved_facts)
            system_text += (
                f"\n\n【你记得的关于磊哥的事情——"
                f"只在磊哥问起时才简短提及】\n{facts_text}"
            )

        # 3. 注入危机指令（如果触发）
        if crisis_mode:
            system_text += build_crisis_instruction(self.friend_name)

        # 4. 注入"我们在"指令（如果触发）
        if we_are_here_count is not None and 1 <= we_are_here_count <= 3:
            system_text += "\n\n【特殊指令】\n"
            system_text += build_we_are_here_instruction(
                self.friend_name, we_are_here_count
            )

        messages.append({"role": "system", "content": system_text})

        # 5. 对话历史（最近 N 轮）
        recent = history[-self.max_history_rounds * 2 :]
        for msg in recent:
            messages.append({"role": msg.role, "content": msg.content})

        # 6. 当前用户输入
        messages.append({"role": "user", "content": user_text})

        logger.debug(
            "上下文构建完成: %d 条消息, system %d chars",
            len(messages),
            len(system_text),
        )
        return messages
