"""
小黄 · 向量记忆存储

基于 Chroma 的事实数据库。
记住一切，但几乎不主动提起。
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("xiaohuang.memory.store")


class MemoryStore:
    """
    向量记忆存储（Chroma）

    存储从对话中提取的事实卡片。
    只在磊哥主动问起或对话需要上下文时才检索。
    """

    def __init__(self, persist_dir: Path):
        self.persist_dir = persist_dir
        persist_dir.mkdir(parents=True, exist_ok=True)

        try:
            import chromadb

            self.client = chromadb.PersistentClient(path=str(persist_dir))
            self.collection = self.client.get_or_create_collection(
                name="magege_facts",
                metadata={"hnsw:space": "cosine"},
            )
            logger.info("Chroma 向量库已初始化: %s", persist_dir)
        except ImportError:
            logger.warning("chromadb 未安装，记忆系统降级为无记忆模式")
            self.client = None
            self.collection = None

    @property
    def available(self) -> bool:
        return self.collection is not None

    def add_fact(self, content: str, fact_type: str = ""):
        """
        存储一条事实

        Args:
            content: 事实内容，如 "磊哥有个儿子叫小宇，6岁"
            fact_type: 类型标签 "人物" | "事件" | "偏好" | "日期"
        """
        if not self.available:
            return

        doc_id = str(uuid.uuid4())
        metadata = {
            "type": fact_type,
            "timestamp": datetime.now().isoformat(),
        }

        self.collection.add(
            documents=[content],
            metadatas=[metadata],
            ids=[doc_id],
        )
        logger.info("存储事实 [%s]: %s", fact_type, content[:80])

    def retrieve(self, query: str, top_k: int = 3) -> list[str]:
        """
        检索相关记忆

        Args:
            query: 检索查询
            top_k: 返回最相关的几条

        Returns:
            相关事实列表
        """
        if not self.available:
            return []

        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=min(top_k, self.collection.count() or 1),
            )

            documents = results.get("documents", [[]])[0]
            metadatas = results.get("metadatas", [[]])[0]

            # 记忆衰减：降低超过 6 个月的记忆权重
            filtered = []
            for doc, meta in zip(documents, metadatas):
                ts = meta.get("timestamp", "")
                if ts:
                    try:
                        stored_time = datetime.fromisoformat(ts)
                        months = (datetime.now() - stored_time).days / 30
                        if months > 12:
                            # 超过 12 个月：仍然返回但标注（让 LLM 自行判断）
                            filtered.append(f"{doc}（很久以前的事了）")
                        else:
                            filtered.append(doc)
                    except (ValueError, TypeError):
                        filtered.append(doc)
                else:
                    filtered.append(doc)

            logger.info("检索到 %d 条记忆 (query: %s)", len(filtered), query[:30])
            return filtered

        except Exception as e:
            logger.error("记忆检索失败: %s", e)
            return []

    def forget(self, query: str) -> int:
        """
        删除与查询相关的记忆（"别记这个了"功能）

        Returns:
            删除的条目数
        """
        if not self.available:
            return 0

        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=3,
            )
            ids = results.get("ids", [[]])[0]
            if ids:
                self.collection.delete(ids=ids)
                logger.info("已忘记 %d 条记忆 (query: %s)", len(ids), query[:30])
            return len(ids)
        except Exception as e:
            logger.error("忘记记忆失败: %s", e)
            return 0

    def count(self) -> int:
        """当前记忆总条数"""
        if not self.available:
            return 0
        return self.collection.count()
