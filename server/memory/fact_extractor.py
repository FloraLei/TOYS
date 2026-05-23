"""
小黄 · 事实卡片提取器

对话结束后，调用 LLM 从对话中提取客观事实。
不做情感标记——所有事实都是"普通的"。
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from server.core.llm_adapter import LLMAdapter
from server.memory.memory_store import MemoryStore
from server.storage.models import Message

logger = logging.getLogger("xiaohuang.memory.extractor")


class FactExtractor:
    """
    事实卡片提取器

    在每次对话结束后（5 分钟无互动），
    自动从对话中提取关于磊哥的客观事实。
    """

    def __init__(self, llm: LLMAdapter, memory: MemoryStore):
        self.llm = llm
        self.memory = memory

    async def extract_and_store(self, messages: list[Message]) -> int:
        """
        从一组对话消息中提取事实并存储

        Args:
            messages: 对话消息列表

        Returns:
            提取并存储的事实条数
        """
        if not messages:
            return 0

        # 只提取包含用户消息的对话
        user_messages = [m for m in messages if m.role == "user"]
        if not user_messages:
            return 0

        # 构建对话文本
        conv_text = self._format_conversation(messages)

        # 调用 LLM 提取事实
        try:
            raw_facts = await self.llm.extract_facts(conv_text)
        except Exception as e:
            logger.error("事实提取 LLM 调用失败: %s", e)
            return 0

        # 解析并存储
        facts = self._parse_facts(raw_facts)
        stored = 0
        for fact_type, fact_content in facts:
            self.memory.add_fact(fact_content, fact_type)
            stored += 1

        logger.info("从 %d 条消息中提取了 %d 条事实", len(messages), stored)
        return stored

    def _format_conversation(self, messages: list[Message]) -> str:
        """格式化对话文本"""
        lines = []
        for msg in messages:
            role = "磊哥" if msg.role == "user" else "小黄"
            lines.append(f"{role}：{msg.content}")
        return "\n".join(lines)

    def _parse_facts(self, raw: str) -> list[tuple[str, str]]:
        """
        解析 LLM 返回的事实列表

        格式: [类型] 事实陈述

        Returns:
            [(fact_type, fact_content), ...]
        """
        facts = []
        pattern = re.compile(r'\[(\w+)\]\s*(.+)')

        for line in raw.strip().split("\n"):
            line = line.strip()
            if not line:
                continue

            match = pattern.match(line)
            if match:
                fact_type = match.group(1)
                fact_content = match.group(2).strip()
                if fact_content:
                    facts.append((fact_type, fact_content))

        return facts
