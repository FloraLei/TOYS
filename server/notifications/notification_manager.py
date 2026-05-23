"""
小黄 · 通知总控

协调微信、短信和邮件三个通道，根据预警级别进行分级投递。
在发送成功后，自动将发送记录保存至 SQLite。
"""

from __future__ import annotations

import logging
import smtplib
import asyncio
from datetime import datetime
from email.mime.text import MIMEText
from email.header import Header
from typing import Optional

from server.config import XiaohuangConfig
from server.storage.database import Database
from server.storage.models import NotificationRecord
from server.notifications.serverchan import ServerChanService
from server.notifications.aliyun_sms import AliyunSmsService
from server.notifications.templates import (
    YELLOW_WECHAT_TITLE,
    YELLOW_WECHAT_CONTENT,
    ORANGE_WECHAT_TITLE,
    ORANGE_WECHAT_CONTENT,
    ORANGE_SMS_CONTENT,
    RED_WECHAT_TITLE,
    RED_WECHAT_CONTENT,
    RED_SMS_CONTENT,
    RED_EMAIL_SUBJECT,
    RED_EMAIL_CONTENT,
)

logger = logging.getLogger("xiaohuang.notifications.manager")


class NotificationManager:
    """通知总控管理器"""

    def __init__(self, db: Database, config: XiaohuangConfig):
        self.db = db
        self.config = config

        self.serverchan = ServerChanService(config.notification.serverchan_key)
        self.sms = AliyunSmsService(
            access_key_id=config.audio.ali_access_key_id, # 阿里云 access key 共用
            access_key_secret=config.audio.ali_access_key_secret,
            sign_name=config.notification.sms_sign_name,
            template_code=config.notification.sms_template_code,
            fuyue_phone=config.notification.fuyue_phone,
        )

    async def send_alert(self, level: str, reason: str = "") -> bool:
        """
        触发一个级别的预警通知，执行分级投递并记录到 SQLite。
        
        Args:
            level: "yellow" | "orange" | "red"
            reason: 触发预警的具体技术原因（日志使用）
        """
        logger.warning("开始发送 [%s] 级别预警通知! 触发原因: %s", level, reason)
        success = False

        if level == "yellow":
            success = await self._send_yellow_alert()
        elif level == "orange":
            success = await self._send_orange_alert()
        elif level == "red":
            success = await self._send_red_alert()
        else:
            logger.error("未知的预警级别: %s", level)
            return False

        logger.info("[%s] 级别预警通知投递完成。最终结果: %s", level, "成功" if success else "失败")
        return success

    async def _send_yellow_alert(self) -> bool:
        """黄色预警：微信单通道投递"""
        # Server 酱微信推送
        ok = await self.serverchan.send_wechat(
            title=YELLOW_WECHAT_TITLE,
            content=YELLOW_WECHAT_CONTENT,
        )
        self._record_notification("yellow", "serverchan", ok)
        return ok

    async def _send_orange_alert(self) -> bool:
        """橙色预警：微信 + 短信双通道投递"""
        # 1. 微信
        wechat_ok = await self.serverchan.send_wechat(
            title=ORANGE_WECHAT_TITLE,
            content=ORANGE_WECHAT_CONTENT,
        )
        self._record_notification("orange", "serverchan", wechat_ok)

        # 2. 短信
        # 橙色短信模板变量
        sms_params = {"name": "磊哥", "status": "低落"}
        sms_ok = await self.sms.send_sms(
            content_summary=ORANGE_SMS_CONTENT,
            template_param=sms_params,
        )
        self._record_notification("orange", "sms", sms_ok)

        return wechat_ok or sms_ok

    async def _send_red_alert(self) -> bool:
        """红色警报：微信 + 短信 + 邮件三通道投递"""
        # 1. 微信
        wechat_ok = await self.serverchan.send_wechat(
            title=RED_WECHAT_TITLE,
            content=RED_WECHAT_CONTENT,
        )
        self._record_notification("red", "serverchan", wechat_ok)

        # 2. 短信
        sms_params = {"name": "磊哥", "status": "危机"}
        sms_ok = await self.sms.send_sms(
            content_summary=RED_SMS_CONTENT,
            template_param=sms_params,
        )
        self._record_notification("red", "sms", sms_ok)

        # 3. 邮件 (备用紧急通道)
        email_ok = await self._send_backup_email()
        self._record_notification("red", "email", email_ok)

        return wechat_ok or sms_ok or email_ok

    def _record_notification(self, level: str, channel: str, success: bool):
        """将通知发送结果写入数据库"""
        try:
            record = NotificationRecord(
                level=level,
                sent_at=datetime.now(),
                channel=channel,
                success=success,
            )
            self.db.add_notification(record)
            logger.debug("已保存通知发送记录: level=%s, channel=%s, success=%s", level, channel, success)
        except Exception as e:
            logger.error("保存通知记录到 SQLite 失败: %s", e)

    async def _send_backup_email(self) -> bool:
        """发送备份通知邮件（在 asyncio 线程池中执行阻塞的 SMTP）"""
        email_cfg = self.config.notification
        if not email_cfg.fuyue_email or not email_cfg.email_smtp_host:
            logger.warning("邮件配置未完善，跳过备份邮件投递")
            return False

        logger.info("尝试发送备份邮件至 %s", email_cfg.fuyue_email)

        def _blocking_send():
            try:
                msg = MIMEText(RED_EMAIL_CONTENT, "plain", "utf-8")
                msg["Subject"] = Header(RED_EMAIL_SUBJECT, "utf-8")
                msg["From"] = Header(f"小黄 <{email_cfg.email_sender}>", "utf-8")
                msg["To"] = Header(email_cfg.fuyue_email, "utf-8")

                # 根据端口决定是否使用 SSL 还是普通连接 + STARTTLS
                if email_cfg.email_smtp_port == 465:
                    server = smtplib.SMTP_SSL(
                        email_cfg.email_smtp_host,
                        email_cfg.email_smtp_port,
                        timeout=10.0,
                    )
                else:
                    server = smtplib.SMTP(
                        email_cfg.email_smtp_host,
                        email_cfg.email_smtp_port,
                        timeout=10.0,
                    )
                    server.starttls()

                server.login(email_cfg.email_sender, email_cfg.email_password)
                server.sendmail(
                    email_cfg.email_sender,
                    [email_cfg.fuyue_email],
                    msg.as_string(),
                )
                server.close()
                logger.info("备份邮件发送成功！")
                return True
            except Exception as e:
                logger.error("备份邮件发送失败: %s", e)
                return False

        # 在默认执行器（线程池）中异步执行
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _blocking_send)
