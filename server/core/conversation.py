"""
小黄 · 对话引擎

作为整个系统的核心大脑，负责协调 ASR、触发器、记忆、LLM、TTS 和状态监测。
实现高克制性的对话流和后台任务管理。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Optional, Tuple

from server.config import XiaohuangConfig
from server.core.context_builder import ContextBuilder
from server.core.llm_adapter import LLMAdapter
from server.memory.memory_store import MemoryStore
from server.memory.passive_retriever import PassiveRetriever
from server.memory.fact_extractor import FactExtractor
from server.storage.database import Database
from server.storage.models import Session, Message
from server.triggers.trigger_engine import TriggerEngine, TriggerResult
from server.utils.text_analysis import post_process_response, count_words

logger = logging.getLogger("xiaohuang.core.conversation")


class ConversationEngine:
    """
    对话引擎 - 小黄的大脑
    
    职责：
    1. 接收 ASR 识别出的文本
    2. 计算今日统计，作为触发器输入
    3. 检查触发器（危机 > 假装没事 > 固定回复等）
    4. 检索被动记忆
    5. 构建 LLM 上下文并调用 LLM
    6. 对回复进行严格后处理（克制化）
    7. 更新数据库对话历史，管理后台事实提取任务
    """

    def __init__(
        self,
        db: Database,
        memory_store: MemoryStore,
        llm_adapter: LLMAdapter,
        config: XiaohuangConfig,
    ):
        self.db = db
        self.memory_store = memory_store
        self.llm = llm_adapter
        self.config = config

        self.context_builder = ContextBuilder(
            max_history_rounds=config.memory.short_term_rounds
        )
        self.trigger_engine = TriggerEngine(db, config.trigger)
        self.retriever = PassiveRetriever(memory_store, config.memory.retrieval_top_k)
        self.extractor = FactExtractor(llm_adapter, memory_store)

        # 跟踪事实提取的后台任务
        self._extraction_tasks: dict[int, asyncio.Task] = {}

    def get_or_create_session(self) -> Session:
        """获取当前活跃会话，如果没有则新建一个"""
        session = self.db.get_active_session()
        if not session:
            session = self.db.create_session()
            logger.info("创建了新的会话 Session ID: %d", session.id)
        return session

    def close_active_session(self):
        """关闭当前的活跃会话"""
        session = self.db.get_active_session()
        if session:
            self.db.end_session(session.id)
            logger.info("已关闭会话 Session ID: %d", session.id)
            # 立即触发事实提取
            self._schedule_fact_extraction(session.id, delay_s=0)

    async def handle_message(
        self,
        user_text: str,
        is_last_message: bool = False,
    ) -> str:
        """
        处理磊哥说的话，返回小黄的回复
        
        Args:
            user_text: 用户说的话
            is_last_message: 是否是本轮对话的最后一条（用于 T-02 深夜提醒）
            
        Returns:
            小黄的回复文本
        """
        session = self.get_or_create_session()
        session_id = session.id
        assert session_id is not None

        # 取消已有的延迟提取任务（如果磊哥又说话了）
        if session_id in self._extraction_tasks:
            self._extraction_tasks[session_id].cancel()
            logger.debug("取消了 Session %d 的待提取任务，因为磊哥又说话了", session_id)

        # 1. 计算触发器所需的统计信息（7天平均字数和今天句数等）
        today_stats = self._get_trigger_stats()

        # 2. 检查触发器 (危机检测, "假装没事"检测, 固定回复, 深夜提醒标记)
        trigger_res = self.trigger_engine.check_text_input(
            user_text,
            today_stats=today_stats,
            is_last_message=is_last_message,
        )

        response_text = ""

        # 3. 处理"别记这个了"等显式记忆删除请求
        forget_reply = self.retriever.handle_forget_request(user_text)
        if forget_reply:
            response_text = forget_reply
            trigger_res.use_llm = False
            trigger_res.source = "forget_request"

        # 4. 根据触发器结果决定是否走 LLM
        if trigger_res.use_llm:
            # A. 被动记忆检索
            is_pretend_okay = trigger_res.source == "M-01"
            is_crisis = trigger_res.is_crisis_mode
            retrieved_facts = self.retriever.maybe_retrieve(
                user_text,
                is_pretend_okay=is_pretend_okay,
                is_crisis=is_crisis,
            )

            # B. 获取对话历史
            history = self.db.get_recent_messages(session_id, limit=self.config.memory.short_term_rounds)

            # C. 构建 Context (包含被动记忆、危机/我们在指令注入)
            messages = self.context_builder.build(
                user_text=user_text,
                history=history,
                retrieved_facts=retrieved_facts,
                crisis_mode=is_crisis,
                we_are_here_count=trigger_res.we_are_here_count,
            )

            # D. 调用 LLM
            try:
                raw_response = await self.llm.chat(messages)
            except Exception as e:
                logger.error("LLM 调用失败: %s，使用最安全回复 '嗯。'", e)
                raw_response = "嗯。"

            # E. 严格后处理
            response_text = post_process_response(raw_response, max_length=self.config.llm.max_tokens)

            # F. 如果是深夜提醒，追加台词
            if trigger_res.source == "T-02":
                response_text = f"{response_text}\n\n你睡吧。"
        else:
            # 绕过 LLM，直接使用触发器的指定回复
            response_text = trigger_res.response_text or "嗯。"

        # 5. 持久化消息到 SQLite
        # 保存用户消息
        self.db.add_message(session_id, "user", user_text)
        # 保存小黄消息
        self.db.add_message(session_id, "assistant", response_text)

        # 6. 安排后台提取事实任务（如果不是强行关闭，则默认5分钟后没有新消息时运行）
        delay_s = self.config.memory.extraction_delay_minutes * 60
        self._schedule_fact_extraction(session_id, delay_s=delay_s)

        # 7. 处理危机情况下的额外状态操作
        if trigger_res.is_crisis_mode and trigger_res.crisis_result:
            # 危机模式可以直接触发相关的监测和即时通知
            logger.warning("进入危机响应状态，回复内容: %s", response_text)

        return response_text

    async def handle_presence(self) -> Optional[str]:
        """
        处理磊哥重新出现的情况（如久静默后回来，或者早上醒来）
        如果是 T-01 (早安) 或者 T-03 (长静默后回来) 触发，返回主动打招呼语句
        """
        session = self.get_or_create_session()
        session_id = session.id

        trigger_res = self.trigger_engine.check_presence()
        if trigger_res.response_text:
            response_text = trigger_res.response_text
            # 记录到数据库
            self.db.add_message(session_id, "assistant", response_text)
            return response_text
        return None

    def handle_sensor_event(self, event_type: str) -> Optional[str]:
        """
        处理传感器事件（摸头、抱起、摇晃等）
        """
        session = self.get_or_create_session()
        session_id = session.id

        trigger_res = self.trigger_engine.check_sensor_event(event_type)
        # 如果不是完全静默，有声音回复
        if trigger_res.response_text:
            response_text = trigger_res.response_text
            self.db.add_message(session_id, "assistant", response_text)
            return response_text
        return None

    def _get_trigger_stats(self) -> dict:
        """获取今天和历史对话的统计信息，提供给触发器引擎"""
        today_msgs = self.db.get_today_user_messages()
        today_count = len(today_msgs)

        # 获取过去 7 天的状态，计算日平均字数或句数
        past_statuses = self.db.get_daily_status_range(7)
        if past_statuses:
            avg_7d = sum(s.message_count for s in past_statuses) / len(past_statuses)
        else:
            avg_7d = 0.0

        return {
            "today_messages": today_count,
            "avg_7d": avg_7d,
        }

    def _schedule_fact_extraction(self, session_id: int, delay_s: float):
        """在后台安排或重新计划事实卡片提取"""
        async def _extraction_job():
            if delay_s > 0:
                await asyncio.sleep(delay_s)
            
            try:
                # 获取该会话的全部消息并提取事实
                messages = self.db.get_session_messages(session_id)
                logger.info("后台开始为会话 %d 提取事实，消息共 %d 条", session_id, len(messages))
                num_extracted = await self.extractor.extract_and_store(messages)
                logger.info("后台事实提取完成：会话 %d 提取了 %d 条事实", session_id, num_extracted)
            except asyncio.CancelledError:
                logger.debug("会话 %d 的事实提取任务被取消", session_id)
            except Exception as e:
                logger.error("会话 %d 的事实提取任务出错: %s", session_id, e)
            finally:
                self._extraction_tasks.pop(session_id, None)

        # 创建后台任务
        task = asyncio.create_task(_extraction_job())
        self._extraction_tasks[session_id] = task
