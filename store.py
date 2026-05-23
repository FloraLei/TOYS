"""
Memory System - 记忆系统

设计原则（v2）：
1. 被动检索为主——只在用户问起时才返回记忆
2. 不主动浮现温暖回忆
3. 状态指标和对话内容分离存储
4. 隐私优先——对话加密、紧急联系人只看抽象指标
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class Fact:
    """从对话中提取的事实"""
    content: str
    fact_type: str  # 'person', 'event', 'preference', 'date'
    device_id: str
    timestamp: datetime


@dataclass
class DailyStatus:
    """每日状态指标（抽象，不含内容）"""
    device_id: str
    date: datetime
    message_count: int = 0
    total_words: int = 0
    avg_message_length: float = 0.0
    negative_keywords: int = 0
    pretend_okay_keywords: int = 0
    crisis_keywords: int = 0
    
    @property
    def wellness_level(self) -> str:
        """对外返回的抽象级别"""
        if self.crisis_keywords > 0:
            return "concern"
        if self.pretend_okay_keywords >= 2:
            return "watch"
        return "ok"


class MemoryStore:
    """记忆系统主接口"""
    
    def __init__(self, db_url: str = None, chroma_url: str = None):
        self.db_url = db_url
        self.chroma_url = chroma_url
        # 实际开发时初始化 PG / Chroma 连接
        self.db = None
        self.chroma = None
    
    async def connect(self):
        """建立数据库连接"""
        # TODO: 实际实现
        # self.db = await asyncpg.connect(self.db_url)
        # self.chroma = chromadb.HttpClient(self.chroma_url)
        logger.info("Memory store connected (stub).")
    
    async def close(self):
        """关闭连接"""
        logger.info("Memory store closed.")
    
    # ============= 对话存储 =============
    
    async def save_conversation(
        self,
        device_id: str,
        role: str,
        content: str,
    ):
        """
        保存一条对话记录。
        注意：内容会被加密存储。
        """
        encrypted = self._encrypt(content)
        # await self.db.execute(
        #     "INSERT INTO conversations (device_id, role, content_encrypted) "
        #     "VALUES ($1, $2, $3)",
        #     device_id, role, encrypted,
        # )
        logger.debug(f"Saved conversation for {device_id}")
    
    async def get_recent_conversation(
        self, device_id: str, n: int = 10
    ) -> list:
        """获取最近 n 轮对话（解密返回）"""
        # rows = await self.db.fetch(
        #     "SELECT role, content_encrypted, timestamp FROM conversations "
        #     "WHERE device_id = $1 ORDER BY timestamp DESC LIMIT $2",
        #     device_id, n,
        # )
        # return [
        #     {
        #         "role": r["role"],
        #         "content": self._decrypt(r["content_encrypted"]),
        #         "timestamp": r["timestamp"],
        #     }
        #     for r in rows
        # ]
        return []
    
    # ============= 事实提取和存储 =============
    
    async def extract_and_store_facts(
        self, device_id: str, conversation: list
    ):
        """
        从对话中提取事实，存入向量库。
        
        注意：v2 不打情感标签——所有事实都是"普通的"。
        """
        prompt = self._build_extraction_prompt(conversation)
        
        # 调用 LLM 提取
        # facts = await self.llm.extract(prompt)
        facts = []  # TODO: 实际实现
        
        for fact in facts:
            await self._store_fact(device_id, fact)
    
    async def _store_fact(self, device_id: str, fact: Fact):
        """存入向量库"""
        embedding = await self._embed(fact.content)
        # self.chroma.add(
        #     collection="facts",
        #     documents=[fact.content],
        #     embeddings=[embedding],
        #     metadatas=[{
        #         "device_id": device_id,
        #         "fact_type": fact.fact_type,
        #         "timestamp": fact.timestamp.isoformat(),
        #     }],
        #     ids=[generate_id()],
        # )
        logger.debug(f"Stored fact for {device_id}: {fact.fact_type}")
    
    # ============= 检索（被动模式） =============
    
    async def retrieve_facts(
        self,
        device_id: str,
        query: str,
        only_if_asked: bool = True,
    ) -> list[Fact]:
        """
        检索相关事实。
        
        v2 关键设计：
        - only_if_asked=True 时（默认），只在 query 明确询问过去时返回
        - only_if_asked=False 时，无条件检索（小驴可以这么用）
        """
        if only_if_asked and not self._is_memory_query(query):
            return []  # 不主动浮现
        
        embedding = await self._embed(query)
        # results = self.chroma.query(
        #     collection="facts",
        #     query_embeddings=[embedding],
        #     n_results=5,
        #     where={"device_id": device_id},
        # )
        results = []  # TODO
        
        # 自然遗忘：超过 1 年的事实降低权重
        results = self._apply_temporal_decay(results)
        
        return results
    
    def _is_memory_query(self, query: str) -> bool:
        """判断 query 是否在询问过去"""
        memory_indicators = [
            "记得", "记不记得", "之前", "上次", "那次",
            "我说过", "我跟你说",
        ]
        return any(ind in query for ind in memory_indicators)
    
    def _apply_temporal_decay(self, results):
        """对老的事实降低权重"""
        # TODO: 实现
        return results
    
    # ============= 状态指标 =============
    
    async def update_daily_status(
        self,
        device_id: str,
        user_message: str,
    ):
        """
        每次对话后更新状态指标。
        注意：只更新抽象指标，不存内容。
        """
        today = datetime.now().date()
        
        # 检测各类关键词
        pretend_okay_kw = self._count_keywords(
            user_message,
            ["还行", "没事", "还好", "不用", "我能扛", "自己来"],
        )
        crisis_kw = self._count_keywords(
            user_message,
            ["想死", "不想活", "想消失", "撑不下去", "活着没意思"],
        )
        negative_kw = self._count_keywords(
            user_message,
            ["累", "烦", "难", "不行", "没意思"],
        )
        
        # 更新（upsert）
        # await self.db.execute("""
        #     INSERT INTO daily_status (
        #         device_id, date, message_count, total_words,
        #         pretend_okay_keywords, crisis_keywords, negative_keywords
        #     ) VALUES ($1, $2, 1, $3, $4, $5, $6)
        #     ON CONFLICT (device_id, date) DO UPDATE SET
        #         message_count = daily_status.message_count + 1,
        #         total_words = daily_status.total_words + $3,
        #         pretend_okay_keywords = daily_status.pretend_okay_keywords + $4,
        #         crisis_keywords = daily_status.crisis_keywords + $5,
        #         negative_keywords = daily_status.negative_keywords + $6
        # """, device_id, today, len(user_message), pretend_okay_kw, crisis_kw, negative_kw)
        
        logger.debug(f"Updated daily status for {device_id}")
    
    def _count_keywords(self, text: str, keywords: list) -> int:
        return sum(1 for kw in keywords if kw in text)
    
    async def get_daily_status(self, device_id: str) -> DailyStatus:
        """获取今天的状态"""
        # TODO: 查询数据库
        return DailyStatus(device_id=device_id, date=datetime.now())
    
    async def get_recent_status(self, device_id: str, days: int = 14) -> dict:
        """获取最近 N 天的累计状态"""
        # TODO: 聚合查询
        return {
            "crisis_keywords": 0,
            "persistent_pretend_okay_days": 0,
            "pretend_okay_days": 0,
        }
    
    async def get_daily_message_count_avg(
        self, device_id: str, days: int
    ) -> float:
        """获取最近 N 天平均每日对话数"""
        # TODO
        return 0.0
    
    # ============= 触发器历史 =============
    
    async def record_trigger(
        self,
        device_id: str,
        trigger_type: str,
        metadata: dict = None,
    ):
        """记录触发历史"""
        # await self.db.execute(
        #     "INSERT INTO trigger_history (device_id, trigger_type, metadata) "
        #     "VALUES ($1, $2, $3)",
        #     device_id, trigger_type, json.dumps(metadata or {}),
        # )
        pass
    
    async def get_trigger_history(
        self,
        device_id: str,
        trigger_type: str = None,
        limit: int = None,
    ) -> list:
        """获取触发历史"""
        # TODO: 查询
        return []
    
    async def was_triggered_today(
        self, device_id: str, trigger_type: str
    ) -> bool:
        """检查今天是否已触发过"""
        # TODO
        return False
    
    async def get_last_interaction_time(
        self, device_id: str
    ) -> Optional[datetime]:
        """获取最后一次互动时间"""
        # TODO
        return None
    
    # ============= 工具方法 =============
    
    def _encrypt(self, text: str) -> bytes:
        """加密内容"""
        # TODO: 实现 AES 加密
        return text.encode()
    
    def _decrypt(self, ciphertext: bytes) -> str:
        """解密内容"""
        # TODO
        return ciphertext.decode()
    
    async def _embed(self, text: str) -> list[float]:
        """生成 embedding"""
        # TODO: 调用 embedding API
        return []
    
    def _build_extraction_prompt(self, conversation: list) -> str:
        """构建事实提取的 prompt"""
        return f"""从下面这段对话中提取关于用户的事实。

只提取事实，不评价。
每条事实一句话。
标记类型：[人物] [事件] [偏好] [日期]
**不要标记情绪色彩**——不要标 [温暖] 或 [困难]。

格式：
[类型] 事实陈述

对话：
---
{conversation}
---

事实列表：
"""
