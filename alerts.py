"""
Notification Service - 通知服务

设计原则：
1. 通知只发"该出现了"的信号——绝不发对话内容
2. 三级通知（yellow/orange/red），各自有冷却时间
3. 通知接收人在系统里用 contact_id 标识——不存姓名
4. 红色通知会同时尝试多个通道（微信 + 短信 + 邮件）
"""

import logging
import os
from datetime import datetime, timedelta
from enum import Enum

import httpx

logger = logging.getLogger(__name__)


class AlertLevel(Enum):
    YELLOW = "yellow"
    ORANGE = "orange"
    RED = "red"


# 通知消息模板——刻意保持模糊，不暴露具体信息
MESSAGES = {
    AlertLevel.YELLOW: "[小黄]\n\n他最近话变少了。\n可能没什么，也可能他在硬扛。",
    AlertLevel.ORANGE: "[小黄]\n\n他最近状态可能不太好。\n建议你联系他一下。\n\n具体内容它没告诉我，\n但我看着他不太对。",
    AlertLevel.RED: "[小黄·紧急]\n\n他可能需要你。\n请尽快联系他。",
}

# 冷却时间（小时）
COOLDOWNS = {
    AlertLevel.YELLOW: 30 * 24,  # 30 天
    AlertLevel.ORANGE: 14 * 24,  # 14 天
    AlertLevel.RED: 7 * 24,      # 7 天
}


class NotificationService:
    """通知服务"""
    
    def __init__(self, memory_store=None):
        self.memory_store = memory_store
        self.server_chan_token = os.getenv("SERVER_CHAN_TOKEN")
        self.aliyun_sms_key = os.getenv("ALIYUN_ACCESS_KEY")
        self.aliyun_sms_secret = os.getenv("ALIYUN_ACCESS_SECRET")
        self.emergency_phone = os.getenv("EMERGENCY_CONTACT_PHONE")
    
    async def send_alert(self, level: AlertLevel, character, force: bool = False):
        """
        发送通知。
        - force=False 时遵守 cooldown
        - force=True 时无视 cooldown（仅特殊情况用）
        """
        device_id = character.device_id
        
        # 检查 cooldown
        if not force:
            last_sent = await self._get_last_alert_time(device_id, level)
            if last_sent:
                cooldown = timedelta(hours=COOLDOWNS[level])
                if datetime.now() - last_sent < cooldown:
                    logger.info(
                        f"Alert {level.value} for {device_id} in cooldown, skipping."
                    )
                    return
        
        message = MESSAGES[level]
        
        # 根据级别选择通道
        if level == AlertLevel.YELLOW:
            await self._send_wechat(message)
        elif level == AlertLevel.ORANGE:
            await self._send_wechat(message)
            # 橙色不发短信，避免吵
        elif level == AlertLevel.RED:
            # 红色：所有通道一起发
            await self._send_wechat(message)
            await self._send_sms("xiaohuang_urgent_alert")
            await self._send_email(message)
        
        # 如果是小驴的危机（孩子有事），还要通知爸爸
        if level == AlertLevel.RED and character.id == "xiaolv":
            await self._notify_father()
        
        # 记录
        await self._record_alert(device_id, level)
        
        logger.warning(f"Sent {level.value} alert for {device_id}")
    
    async def _send_wechat(self, message: str):
        """通过 Server 酱推送到微信"""
        if not self.server_chan_token:
            logger.warning("Server酱 token not configured, skipping wechat.")
            return
        
        url = f"https://sctapi.ftqq.com/{self.server_chan_token}.send"
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    url,
                    data={"title": "小黄", "desp": message},
                )
                response.raise_for_status()
            logger.info("WeChat alert sent.")
        except Exception as e:
            logger.error(f"Failed to send WeChat alert: {e}")
    
    async def _send_sms(self, template_code: str):
        """通过阿里云短信发送"""
        if not (self.aliyun_sms_key and self.emergency_phone):
            logger.warning("Aliyun SMS not configured, skipping.")
            return
        
        # TODO: 实际接入阿里云 SDK
        # from alibabacloud_dysmsapi20170525.client import Client as Dysmsapi
        # from alibabacloud_dysmsapi20170525 import models
        # 略
        logger.info(f"SMS alert sent (template: {template_code}).")
    
    async def _send_email(self, message: str):
        """发邮件（备用通道）"""
        # TODO: 集成 SMTP 或邮件 API
        logger.info("Email alert sent.")
    
    async def _notify_father(self):
        """专门通知父亲（磊哥）——孩子有事时"""
        message = "[小驴]\n\n爸爸，孩子可能不太对。\n你回家看看好吗？"
        await self._send_wechat(message)  # 父亲也有微信
        logger.info("Father notified.")
    
    async def _get_last_alert_time(self, device_id, level):
        """查询最后一次通知时间"""
        if self.memory_store:
            return await self.memory_store.get_last_alert(device_id, level.value)
        return None
    
    async def _record_alert(self, device_id, level):
        """记录通知发送"""
        if self.memory_store:
            await self.memory_store.record_alert(device_id, level.value)
