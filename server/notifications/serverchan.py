"""
小黄 · Server 酱微信推送

利用 Server 酱服务向客户端推送微信通知。
"""

from __future__ import annotations

import logging
import httpx

logger = logging.getLogger("xiaohuang.notifications.serverchan")


class ServerChanService:
    """Server 酱通知服务"""

    def __init__(self, send_key: str):
        self.send_key = send_key
        self._url = f"https://sctapi.ftqq.com/{send_key}.send"

    @property
    def configured(self) -> bool:
        return bool(self.send_key)

    async def send_wechat(self, title: str, content: str) -> bool:
        """
        向微信推送消息
        
        Args:
            title: 消息标题
            content: 消息 Markdown 内容
            
        Returns:
            是否发送成功
        """
        if not self.configured:
            logger.warning("Server 酱 KEY 未配置，跳过微信通知")
            return False

        payload = {
            "title": title,
            "desp": content,
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(self._url, data=payload)
                resp.raise_for_status()
                data = resp.json()
                
                # Server 酱返回数据格式通常是: {"code": 0, "message": "", "data": {"pushid": "...", ...}}
                # code = 0 or errno = 0 indicates success
                code = data.get("code") or data.get("errno", -1)
                if code == 0:
                    logger.info("微信通知推送成功 (Server 酱)")
                    return True
                else:
                    logger.error("微信通知推送失败 (Server 酱返回错误): %s", data)
                    return False
        except Exception as e:
            logger.error("微信通知请求发生异常: %s", e)
            return False
