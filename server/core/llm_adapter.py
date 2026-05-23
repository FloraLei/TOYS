"""
小黄 · LLM 适配器

支持 Claude（主用）和 Qwen（备用）的统一调用接口。
自动降级：Claude 不可用时切换到 Qwen。
"""

from __future__ import annotations

import logging
from typing import Optional

import httpx

from server.config import LLMConfig

logger = logging.getLogger("xiaohuang.llm")


class LLMAdapter:
    """统一的 LLM 调用接口"""

    def __init__(self, config: LLMConfig):
        self.config = config
        self._client = httpx.AsyncClient(timeout=30.0)

    async def close(self):
        await self._client.aclose()

    async def chat(
        self,
        messages: list[dict],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """
        发送聊天请求

        Args:
            messages: [{"role": "system"|"user"|"assistant", "content": "..."}]
            temperature: 覆盖默认温度
            max_tokens: 覆盖默认最大 token 数

        Returns:
            LLM 回复文本
        """
        temp = temperature or self.config.temperature
        tokens = max_tokens or self.config.max_tokens

        if self.config.active_llm == "claude":
            try:
                return await self._call_claude(messages, temp, tokens)
            except Exception as e:
                logger.warning("Claude 调用失败，降级到 Qwen: %s", e)
                return await self._call_qwen_openai_compat(messages, temp, tokens)
        else:
            return await self._call_qwen_openai_compat(messages, temp, tokens)

    async def _call_claude(
        self,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
    ) -> str:
        """调用 Claude API (Anthropic Messages API)"""
        # 分离 system prompt 和对话消息
        system_text = ""
        chat_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_text += msg["content"] + "\n"
            else:
                chat_messages.append(msg)

        headers = {
            "x-api-key": self.config.claude_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        payload = {
            "model": self.config.claude_model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": chat_messages,
        }
        if system_text.strip():
            payload["system"] = system_text.strip()

        resp = await self._client.post(
            f"{self.config.claude_base_url}/v1/messages",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()

        # 提取文本
        text = ""
        for block in data.get("content", []):
            if block.get("type") == "text":
                text += block.get("text", "")

        logger.info("Claude 回复 (%d chars): %s", len(text), text[:100])
        return text

    async def _call_qwen_openai_compat(
        self,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
    ) -> str:
        """调用 Qwen API (OpenAI 兼容格式)"""
        headers = {
            "Authorization": f"Bearer {self.config.qwen_api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.config.qwen_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        resp = await self._client.post(
            f"{self.config.qwen_base_url}/chat/completions",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()

        text = data["choices"][0]["message"]["content"]
        logger.info("Qwen 回复 (%d chars): %s", len(text), text[:100])
        return text

    async def extract_facts(self, conversation_text: str) -> str:
        """
        调用 LLM 提取事实卡片（用较高 token 限制）

        这个任务用 Qwen 即可，省 Claude 的费用。
        """
        messages = [
            {
                "role": "system",
                "content": (
                    "你的任务：从下面这段对话中，提取关于用户的具体事实。\n\n"
                    "只提取**事实**，不提取主观判断。\n"
                    "每条事实用一句话陈述。\n"
                    "标记类型：[人物] [事件] [偏好] [日期]\n\n"
                    "**不要做情感标记**——不要标[温暖]或[困难]。\n"
                    "我们不需要知道哪些是温暖时刻、哪些是困难时刻。\n"
                    "我们只是记录事实。\n\n"
                    "格式：\n[类型] 事实陈述\n\n"
                    "例子：\n"
                    "[人物] 磊哥有个儿子，叫小宇，6岁\n"
                    "[偏好] 磊哥喜欢喝美式咖啡\n"
                    "[事件] 磊哥这周日去了公园\n"
                ),
            },
            {
                "role": "user",
                "content": f"对话内容：\n---\n{conversation_text}\n---\n\n输出事实列表：",
            },
        ]

        # 事实提取用 Qwen（便宜），token 限制放宽
        try:
            return await self._call_qwen_openai_compat(messages, 0.3, 500)
        except Exception:
            # 降级到 Claude
            return await self._call_claude(messages, 0.3, 500)
