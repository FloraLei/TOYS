"""
小黄 · 被动记忆检索器

只在两种情况下检索：
1. 磊哥明确问起 ("你还记得 XXX 吗")
2. 当前对话需要历史上下文 (提到了 LLM 不认识的人/事)

绝不主动浮现记忆。
"""

from __future__ import annotations

import logging
from typing import Optional

from server.memory.memory_store import MemoryStore
from server.utils.text_analysis import needs_retrieval

logger = logging.getLogger("xiaohuang.memory.retriever")


class PassiveRetriever:
    """
    被动记忆检索器

    核心原则：
    - 磊哥不想回头看 → 小黄也不回头看
    - 记忆是小黄的，不是磊哥的
    - 只在磊哥主动问起时才检索
    """

    def __init__(self, memory: MemoryStore, top_k: int = 3):
        self.memory = memory
        self.top_k = top_k

    def maybe_retrieve(
        self,
        user_text: str,
        is_pretend_okay: bool = False,
        is_crisis: bool = False,
    ) -> Optional[list[str]]:
        """
        判断是否需要检索，如果需要则执行

        Args:
            user_text: 用户说的话
            is_pretend_okay: 是否处于"假装没事"模式
            is_crisis: 是否处于危机模式

        Returns:
            检索到的记忆列表，或 None（不检索）
        """
        # ── 绝不检索的场景 ──────────────────────────────

        # 磊哥假装没事时，绝不浮现温暖记忆
        if is_pretend_okay:
            logger.debug("被动检索跳过: 磊哥在假装没事")
            return None

        # 危机时刻，不浮现过去
        if is_crisis:
            logger.debug("被动检索跳过: 危机模式")
            return None

        # ── 判断是否需要检索 ────────────────────────────

        if not needs_retrieval(user_text):
            return None

        # ── 执行检索 ───────────────────────────────────

        results = self.memory.retrieve(user_text, self.top_k)
        if results:
            logger.info("被动检索成功: %d 条记忆", len(results))
        return results if results else None

    def handle_forget_request(self, user_text: str) -> Optional[str]:
        """
        处理"别记这个了"的请求

        Args:
            user_text: 用户说的话

        Returns:
            回复文本，或 None（不是忘记请求）
        """
        forget_patterns = [
            "别记这个了",
            "忘了这个",
            "别记了",
            "你忘掉",
            "不要记这个",
        ]

        if not any(p in user_text for p in forget_patterns):
            return None

        # 尝试删除相关记忆
        deleted = self.memory.forget(user_text)
        if deleted > 0:
            logger.info("已忘记 %d 条记忆", deleted)
            return "嗯，忘了。"
        else:
            return "嗯。"
