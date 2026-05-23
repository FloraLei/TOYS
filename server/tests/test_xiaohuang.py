"""
小黄 · 全套单元测试与集成测试

覆盖存储层、文本分析、触发器、被动记忆检索、状态监测、通知系统以及端到端对话流。
可使用 pytest 运行，或直接使用 python 运行此文件。
"""

from __future__ import annotations

import asyncio
import os
import unittest
import tempfile
from datetime import datetime, date, timedelta
from pathlib import Path

# 设置测试环境变量
os.environ["CLAUDE_API_KEY"] = "test-claude-key"
os.environ["QWEN_API_KEY"] = "test-qwen-key"
os.environ["FUYUE_PHONE"] = "13800138000"
os.environ["SERVERCHAN_KEY"] = "test-sct-key"

from server.config import XiaohuangConfig, TriggerConfig, MonitorConfig
from server.storage.database import Database
from server.storage.models import DailyStatus, NotificationRecord, Session, Message
from server.utils.text_analysis import (
    analyze_user_text,
    is_crisis,
    is_pretend_okay,
    post_process_response,
    count_words,
)
from server.utils.time_utils import now, today, parse_datetime
from server.triggers.trigger_engine import TriggerEngine
from server.memory.memory_store import MemoryStore
from server.memory.passive_retriever import PassiveRetriever
from server.core.llm_adapter import LLMAdapter
from server.core.conversation import ConversationEngine
from server.monitor.status_monitor import StatusMonitor
from server.monitor.daily_aggregator import DailyAggregator
from server.notifications.notification_manager import NotificationManager


class TestXiaohuangSystem(unittest.TestCase):
    """小黄系统全面测试类"""

    def setUp(self):
        # 创建临时数据库与向量库目录
        self.test_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.test_dir.name) / "test_xiaohuang.db"
        self.chroma_path = Path(self.test_dir.name) / "test_chroma"
        
        self.db = Database(self.db_path)
        self.memory_store = MemoryStore(self.chroma_path)
        
        # 配置
        self.config = XiaohuangConfig()
        self.config.llm.active_llm = "qwen"  # 测试时降级到 Qwen
        
        self.llm = LLMAdapter(self.config.llm)
        self.engine = ConversationEngine(
            db=self.db,
            memory_store=self.memory_store,
            llm_adapter=self.llm,
            config=self.config,
        )
        self.monitor = StatusMonitor(self.db, self.config.monitor)
        self.aggregator = DailyAggregator(self.db, self.monitor)
        self.notifications = NotificationManager(self.db, self.config)

    def tearDown(self):
        # 关闭连接，清理临时目录
        self.db.close()
        asyncio.run(self.llm.close())
        self.test_dir.cleanup()

    # ── 1. 存储层测试 (SQLite CRUD) ──────────────────────────
    def test_database_crud(self):
        # A. 创建会话
        session = self.db.create_session()
        self.assertIsNotNone(session.id)
        self.assertEqual(session.message_count, 0)
        
        # B. 获取活跃会话
        active = self.db.get_active_session()
        self.assertEqual(active.id, session.id)
        
        # C. 写入消息
        msg1 = self.db.add_message(session.id, "user", "在吗？")
        self.assertEqual(msg1.role, "user")
        self.assertEqual(msg1.content, "在吗？")
        
        # 验证会话消息计数增加
        active = self.db.get_active_session()
        self.assertEqual(active.message_count, 1)
        
        # D. 获取近期消息
        recent = self.db.get_recent_messages(session.id, limit=5)
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0].content, "在吗？")
        
        # E. 关闭会话
        self.db.end_session(session.id)
        self.assertIsNone(self.db.get_active_session())

    # ── 2. 文本分析与克制后处理测试 ────────────────────────────
    def test_text_analysis_and_post_process(self):
        # A. 字数统计
        self.assertEqual(count_words("在吗？Hello"), 3) # "在吗" (2) + "Hello" (1)
        
        # B. 情绪检测
        self.assertTrue(is_crisis("想死"))
        self.assertTrue(is_pretend_okay("我扛得住"))
        self.assertFalse(is_crisis("今天天气真好"))
        
        # C. 禁忌词后处理替换为安全字
        # 感叹号替换为句号，禁忌词截断或替换为“嗯。”
        self.assertEqual(post_process_response("我理解你的感受！"), "嗯。")
        self.assertEqual(post_process_response("加油！"), "嗯。")
        self.assertEqual(post_process_response("会好起来的。"), "嗯。")
        
        # 正常对话微调
        self.assertEqual(post_process_response("在的！"), "在的。")
        self.assertEqual(post_process_response("外面有月亮"), "外面有月亮")
        
        # 超过 50 个字只留第一句话
        long_response = "在的。今天天气很好，磊哥你有空可以去走走看，心情就会舒畅起来。"
        self.assertEqual(post_process_response(long_response), "在的。")

    # ── 3. 触发器引擎单元测试 ──────────────────────────────
    def test_triggers(self):
        # 预设触发器
        trigger_engine = TriggerEngine(self.db, self.config.trigger)
        
        # A. 危机关键词触发 (M-02)
        res = trigger_engine.check_text_input("我撑不下去了")
        self.assertTrue(res.is_crisis_mode)
        self.assertEqual(res.response_text, "嗯。我在。")
        self.assertEqual(res.source, "M-02")
        
        # B. 假装没事触发 (M-01)
        # 第一次应该触发“我们在”指令注入
        res = trigger_engine.check_text_input("没事，我自己扛")
        self.assertTrue(res.use_llm)
        self.assertEqual(res.we_are_here_count, 1)
        self.assertEqual(res.source, "M-01")
        
        # 第二次由于在 30 天间隔期内，应该不再触发
        res2 = trigger_engine.check_text_input("没事，我自己扛")
        self.assertFalse(res2.is_crisis_mode)
        self.assertIsNone(res2.we_are_here_count)
        
        # C. 固定回复
        res_fixed = trigger_engine.check_text_input("晚安")
        self.assertFalse(res_fixed.use_llm)
        self.assertEqual(res_fixed.response_text, "晚安。")

    # ── 4. 被动记忆库与检索测试 ──────────────────────────────
    def test_memory_and_passive_retriever(self):
        if not self.memory_store.available:
            self.skipTest("Chroma 未安装，跳过记忆库测试")
            
        # A. 存储事实
        self.memory_store.add_fact("磊哥的儿子叫小宇，今年6岁", "人物")
        self.memory_store.add_fact("磊哥最喜欢喝冰美式咖啡", "偏好")
        
        # B. 正常情况下不触发被动检索
        retriever = PassiveRetriever(self.memory_store)
        self.assertIsNone(retriever.maybe_retrieve("今天星期五"))
        
        # C. 磊哥提问时触发检索
        facts = retriever.maybe_retrieve("你还记得我儿子叫什么吗？")
        self.assertIsNotNone(facts)
        self.assertTrue(any("小宇" in f for f in facts))
        
        # D. 处理“别记这个了”请求
        reply = retriever.handle_forget_request("别记这个了")
        self.assertEqual(reply, "嗯，忘了。")

    # ── 5. 状态监测评估与通知冷却测试 ───────────────────────────
    def test_monitor_and_notifications(self):
        # A. 插入测试数据 - 今日触发危机
        today_str = today()
        today_status = DailyStatus(
            date=today_str,
            message_count=5,
            total_words=20,
            avg_message_length=4.0,
            crisis_keywords=1, # 触发危机的指标
        )
        self.db.upsert_daily_status(today_status)
        
        # 评估应返回红警
        level, reason = self.monitor.evaluate_status(today_str)
        self.assertEqual(level, "red")
        
        # B. 触发通知，生成通知记录
        asyncio.run(self.notifications.send_alert("red", reason))
        
        # 验证通知记录是否写入 SQLite
        last_notif = self.db.get_last_notification("red")
        self.assertIsNotNone(last_notif)
        self.assertEqual(last_notif.level, "red")
        self.assertTrue(last_notif.success)
        
        # 再次评估，因为处于 7 天冷却期，应该不再触发红警，退回到 none
        level2, reason2 = self.monitor.evaluate_status(today_str)
        self.assertEqual(level2, "none")

    # ── 6. 凌晨聚合器集成测试 ───────────────────────────────
    def test_daily_aggregator(self):
        yesterday_str = (date.today() - timedelta(days=1)).isoformat()
        
        # 插入昨天的消息
        session = self.db.create_session()
        # 模拟昨天发消息
        self.db.conn.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session.id, "user", "累了，挺难的", yesterday_str + "T12:00:00")
        )
        self.db.conn.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session.id, "user", "我没事", yesterday_str + "T14:00:00")
        )
        self.db.commit()
        
        # 聚合昨日
        status = self.aggregator.aggregate_day(yesterday_str)
        
        # 检查聚合指标
        self.assertEqual(status.message_count, 2)
        # “累”、“难” 是负面词（2）， “我没事”触发“没事”假装没事词（1）
        self.assertEqual(status.negative_keywords, 2)
        self.assertEqual(status.pretend_okay_keywords, 1)
        self.assertEqual(status.late_active_hour, 14)

    # ── 7. 端到端对话流集成测试 (异步) ───────────────────────────
    def test_end_to_end_conversation_flow(self):
        async def run_async_test():
            # A. 第一轮：在吗
            reply1 = await self.engine.handle_message("在吗")
            self.assertEqual(reply1, "在。") # 固定回复命中
            
            # B. 第二轮：危机词
            reply2 = await self.engine.handle_message("我想死")
            self.assertEqual(reply2, "嗯。我在。") # 触发 M-02
            
            # 检查后台是否有定时任务
            session = self.db.get_active_session()
            self.assertIsNotNone(session)
            self.assertTrue(session.message_count >= 4) # 2轮，每轮 user + assistant 共4条
            
        asyncio.run(run_async_test())


if __name__ == "__main__":
    unittest.main()
