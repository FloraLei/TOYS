"""
小黄 · 阿里云短信服务

用于向馥玥的手机号发送短信提醒。
支持在无 SDK 时优雅降级到控制台日志输出。
"""

from __future__ import annotations

import logging
from typing import Optional

try:
    from alibabacloud_dysmsapi20170525.client import Client as Dysmsapi20170525Client
    from alibabacloud_tea_openapi import models as open_api_models
    from alibabacloud_dysmsapi20170525 import models as dysmsapi_20170525_models
    from alibabacloud_tea_util.client import Client as UtilClient
    HAS_ALI_SDK = True
except ImportError:
    HAS_ALI_SDK = False

logger = logging.getLogger("xiaohuang.notifications.sms")


class AliyunSmsService:
    """阿里云短信服务封装"""

    def __init__(
        self,
        access_key_id: str,
        access_key_secret: str,
        sign_name: str,
        template_code: str,
        fuyue_phone: str,
    ):
        self.access_key_id = access_key_id
        self.access_key_secret = access_key_secret
        self.sign_name = sign_name
        self.template_code = template_code
        self.fuyue_phone = fuyue_phone

        self.client: Optional[Dysmsapi20170525Client] = None
        if HAS_ALI_SDK and access_key_id and access_key_secret:
            try:
                config = open_api_models.Config(
                    access_key_id=access_key_id,
                    access_key_secret=access_key_secret,
                )
                config.endpoint = "dysmsapi.aliyuncs.com"
                self.client = Dysmsapi20170525Client(config)
                logger.info("阿里云短信 SDK 客户端初始化成功")
            except Exception as e:
                logger.error("阿里云短信客户端初始化失败: %s", e)

    @property
    def configured(self) -> bool:
        return bool(self.fuyue_phone)

    async def send_sms(self, content_summary: str, template_param: Optional[dict] = None) -> bool:
        """
        向馥玥发送短信
        
        Args:
            content_summary: 短信内容摘要（在降级打印日志时展示）
            template_param: 阿里云短信模板变量，如 {"code": "123456"} 或 {"name": "磊哥"}
            
        Returns:
            是否发送成功
        """
        if not self.configured:
            logger.warning("接收手机号为空，跳过短信发送")
            return False

        logger.info("尝试发送短信给 %s: %s", self.fuyue_phone, content_summary)

        # ── 降级测试通道：如果未安装 SDK 或未配置 API Key ──────────────────
        if not self.client:
            logger.warning(
                "[短信降级] 由于未配置阿里云密钥或未安装 alibabacloud_dysmsapi20170525 库，短信转为控制台日志:\n"
                "----------------------------------------\n"
                "接收人: %s\n"
                "短信签名: %s\n"
                "模板 ID: %s\n"
                "参数: %s\n"
                "模拟文案: %s\n"
                "----------------------------------------",
                self.fuyue_phone,
                self.sign_name,
                self.template_code,
                template_param,
                content_summary,
            )
            return True

        # ── 阿里云 SDK 真实发送通道 ──────────────────
        try:
            import json
            param_str = json.dumps(template_param or {})
            
            request = dysmsapi_20170525_models.SendSmsRequest(
                phone_numbers=self.fuyue_phone,
                sign_name=self.sign_name,
                template_code=self.template_code,
                template_param=param_str,
            )
            
            # 使用 alibabacloud_tea_util 的 runtime 进行配置
            runtime = UtilClient.RuntimeOptions()
            resp = await self.client.send_sms_with_options_async(request, runtime)
            
            if resp.body.code == "OK":
                logger.info("阿里云短信发送成功！BizId: %s", resp.body.biz_id)
                return True
            else:
                logger.error(
                    "阿里云短信发送失败, 错误码: %s, 原因: %s",
                    resp.body.code,
                    resp.body.message,
                )
                return False
        except Exception as e:
            logger.error("阿里云短信发送异常: %s", e)
            return False
