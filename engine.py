"""
Trigger Engine - 触发器引擎

核心职责：
1. 在 LLM 调用前，判断应该注入哪些触发器标记
2. 维护触发器的状态（频率限制、cooldown 等）
3. 处理"我们在"这种关键时刻的精确触发

设计原则：
- 触发器不直接生成文本——它们只生成"标记"
- LLM 看到标记后，按 system_prompt 中定义的规则响应
- 这样保证了一致性和可控性
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class TriggerType(Enum):
    """所有可能的触发器类型"""
    MORNING_GREETING = "morning_greeting"
    LATE_NIGHT = "late_night"
    LONG_SILENCE = "long_silence"
    PRETEND_OKAY = "pretend_okay"
    CRISIS = "crisis"
    AFTER_SCHOOL = "after_school"  # 小驴专用
    BEDTIME = "bedtime"  # 小驴专用


@dataclass
class TriggerResult:
    """触发器评估结果"""
    triggered: bool
    trigger_type: Optional[TriggerType] = None
    metadata: Optional[dict] = None  # 比如 we_are_here 的 count
    
    def to_injection(self) -> str:
        """转换成 prompt 中的注入标记"""
        if not self.triggered:
            return ""
        
        meta_str = ""
        if self.metadata:
            meta_str = " ".join(f"{k}={v}" for k, v in self.metadata.items())
        
        return f"[TRIGGER: {self.trigger_type.value.upper()} {meta_str}]"


class TriggerEngine:
    """触发器引擎"""
    
    def __init__(self, characters: dict, memory_store=None):
        self.characters = characters
        self.memory_store = memory_store
    
    async def evaluate_all(
        self,
        device_id: str,
        user_message: str,
        context: dict,
    ) -> list[TriggerResult]:
        """
        对单条用户消息评估所有触发器。
        返回触发的标记列表。
        """
        character_id = context.get("character_id")
        character = self.characters.get(character_id)
        if not character:
            return []
        
        results = []
        
        # 按优先级评估（危机最优先）
        # 1. 危机响应（最高优先级）
        crisis = await self._check_crisis(character, user_message, device_id)
        if crisis.triggered:
            results.append(crisis)
            return results  # 危机触发后不评估其他
        
        # 2. "我们在"（关键时刻）
        if character.id == "xiaohuang":
            we_are_here = await self._check_we_are_here(
                character, user_message, device_id
            )
            if we_are_here.triggered:
                results.append(we_are_here)
        
        # 3. 时间触发
        time_trigger = await self._check_time_based(character, device_id)
        if time_trigger.triggered:
            results.append(time_trigger)
        
        # 4. 沉默触发
        silence = await self._check_long_silence(character, device_id)
        if silence.triggered:
            results.append(silence)
        
        return results
    
    async def _check_crisis(
        self, character, user_message: str, device_id: str
    ) -> TriggerResult:
        """检测危机关键词"""
        crisis_config = character.config["triggers"].get("crisis", {})
        if not crisis_config.get("enabled"):
            return TriggerResult(triggered=False)
        
        keywords = crisis_config.get("keywords", [])
        if any(kw in user_message for kw in keywords):
            logger.warning(f"CRISIS DETECTED for {device_id}")
            
            # 记录触发历史
            await self._record_trigger(
                device_id=device_id,
                trigger_type=TriggerType.CRISIS,
                metadata={"matched_keyword": "<redacted>"},
            )
            
            return TriggerResult(
                triggered=True,
                trigger_type=TriggerType.CRISIS,
            )
        
        return TriggerResult(triggered=False)
    
    async def _check_we_are_here(
        self, character, user_message: str, device_id: str
    ) -> TriggerResult:
        """
        检测"我们在"触发条件。
        这是整个项目最重要的触发器。
        """
        config = character.config["triggers"].get("pretend_okay", {})
        if not config.get("enabled"):
            return TriggerResult(triggered=False)
        
        # 检查关键词
        keywords = config.get("keywords", [])
        has_keyword = any(kw in user_message for kw in keywords)
        
        # 检查沉默模式
        silence_pattern = await self._check_silence_pattern(
            device_id, threshold=config.get("silence_pattern_threshold", 0.5)
        )
        
        if not (has_keyword or silence_pattern):
            return TriggerResult(triggered=False)
        
        # 检查频率限制
        history = await self._get_trigger_history(
            device_id=device_id,
            trigger_type=TriggerType.PRETEND_OKAY,
        )
        
        # 一年最多 3 次
        max_per_year = config.get("max_triggers_per_year", 3)
        if len(history) >= max_per_year:
            return TriggerResult(triggered=False)
        
        # 间隔至少 30 天
        min_interval_days = config.get("min_interval_days", 30)
        if history:
            last_triggered = history[-1].triggered_at
            days_since = (datetime.now() - last_triggered).days
            if days_since < min_interval_days:
                return TriggerResult(triggered=False)
        
        count = len(history) + 1
        
        logger.info(f"WE_ARE_HERE triggered for {device_id}, count={count}")
        
        await self._record_trigger(
            device_id=device_id,
            trigger_type=TriggerType.PRETEND_OKAY,
            metadata={"count": count},
        )
        
        return TriggerResult(
            triggered=True,
            trigger_type=TriggerType.PRETEND_OKAY,
            metadata={"count": count},
        )
    
    async def _check_time_based(
        self, character, device_id: str
    ) -> TriggerResult:
        """时间相关触发：早安、晚安"""
        now = datetime.now()
        hour = now.hour
        
        # 早安
        morning = character.config["triggers"].get("morning_greeting", {})
        if morning.get("enabled"):
            if morning["start_hour"] <= hour < morning["end_hour"]:
                if not await self._already_triggered_today(
                    device_id, TriggerType.MORNING_GREETING
                ):
                    await self._record_trigger(
                        device_id, TriggerType.MORNING_GREETING
                    )
                    return TriggerResult(
                        triggered=True,
                        trigger_type=TriggerType.MORNING_GREETING,
                    )
        
        # 晚安
        late_night = character.config["triggers"].get("late_night", {})
        if late_night.get("enabled"):
            if hour >= late_night["start_hour"]:
                if not await self._already_triggered_today(
                    device_id, TriggerType.LATE_NIGHT
                ):
                    await self._record_trigger(
                        device_id, TriggerType.LATE_NIGHT
                    )
                    return TriggerResult(
                        triggered=True,
                        trigger_type=TriggerType.LATE_NIGHT,
                    )
        
        return TriggerResult(triggered=False)
    
    async def _check_long_silence(
        self, character, device_id: str
    ) -> TriggerResult:
        """长时间沉默后再触发"""
        config = character.config["triggers"].get("long_silence", {})
        if not config.get("enabled"):
            return TriggerResult(triggered=False)
        
        threshold = config.get("silence_threshold_hours", 3)
        last_interaction = await self._get_last_interaction(device_id)
        
        if last_interaction is None:
            return TriggerResult(triggered=False)
        
        hours_since = (datetime.now() - last_interaction).total_seconds() / 3600
        
        if hours_since >= threshold:
            # 检查 cooldown
            cooldown_hours = config.get("cooldown_hours", 3)
            history = await self._get_trigger_history(
                device_id, TriggerType.LONG_SILENCE, limit=1
            )
            if history:
                last_silence_trigger = history[-1].triggered_at
                if (datetime.now() - last_silence_trigger).total_seconds() / 3600 < cooldown_hours:
                    return TriggerResult(triggered=False)
            
            await self._record_trigger(device_id, TriggerType.LONG_SILENCE)
            return TriggerResult(
                triggered=True,
                trigger_type=TriggerType.LONG_SILENCE,
            )
        
        return TriggerResult(triggered=False)
    
    # ============= Helper Methods =============
    
    async def _check_silence_pattern(self, device_id: str, threshold: float) -> bool:
        """
        检查最近 3 天对话量是否低于过去 30 天平均的 threshold 倍。
        这是"假装没事"的环境信号。
        """
        if not self.memory_store:
            return False
        
        recent_avg = await self.memory_store.get_daily_message_count_avg(
            device_id, days=3
        )
        baseline_avg = await self.memory_store.get_daily_message_count_avg(
            device_id, days=30
        )
        
        if baseline_avg == 0:
            return False
        
        return (recent_avg / baseline_avg) < threshold
    
    async def _already_triggered_today(
        self, device_id: str, trigger_type: TriggerType
    ) -> bool:
        """检查今天是否已经触发过某类型"""
        if not self.memory_store:
            return False
        return await self.memory_store.was_triggered_today(device_id, trigger_type)
    
    async def _record_trigger(
        self, device_id: str, trigger_type: TriggerType, metadata: dict = None
    ):
        """记录触发历史"""
        if self.memory_store:
            await self.memory_store.record_trigger(
                device_id=device_id,
                trigger_type=trigger_type.value,
                metadata=metadata,
            )
    
    async def _get_trigger_history(
        self, device_id: str, trigger_type: TriggerType, limit: int = None
    ) -> list:
        """获取触发历史"""
        if not self.memory_store:
            return []
        return await self.memory_store.get_trigger_history(
            device_id=device_id,
            trigger_type=trigger_type.value,
            limit=limit,
        )
    
    async def _get_last_interaction(self, device_id: str) -> Optional[datetime]:
        """获取最后一次互动时间"""
        if not self.memory_store:
            return None
        return await self.memory_store.get_last_interaction_time(device_id)
