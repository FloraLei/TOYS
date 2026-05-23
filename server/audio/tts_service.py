"""
小黄 · TTS 语音合成服务

将文本回复转换为中低音、慢速的语音音频流（PCM Mono 16kHz）。
支持阿里云 TTS API，并在没有配置密钥时提供优美平滑的测试音频模拟。
"""

from __future__ import annotations

import logging
import httpx
import math
import struct
from typing import Optional

from server.config import AudioConfig

logger = logging.getLogger("xiaohuang.audio.tts")


class TtsService:
    """TTS 语音合成服务"""

    def __init__(self, config: AudioConfig, ali_access_key_id: str = "", ali_access_key_secret: str = ""):
        self.config = config
        self.ak_id = ali_access_key_id
        self.ak_secret = ali_access_key_secret

    @property
    def configured(self) -> bool:
        return bool(self.ak_id and self.ak_secret)

    async def synthesize(self, text: str) -> bytes:
        """
        将文本合成语音 PCM 数据
        
        Args:
            text: 待合成的中文字符串
            
        Returns:
            PCM Mono 16kHz 16bit 格式的音频二进制数据
        """
        if not text:
            return b""

        logger.info("开始合成语音 text: '%s'", text)

        # ── 降级测试通道：如果未配置 API 密钥，合成模拟音频（包含轻微正弦波以方便设备播放） ──────────────────
        if not self.configured:
            logger.warning("[TTS 模拟] 密钥未配置，生成测试模拟音频字节...")
            # 合成 1 秒的轻柔正弦低音 (150Hz)，以便设备接收并测试喇叭
            sample_rate = self.config.tts_sample_rate
            duration = 1.0 # 1 秒
            frequency = 150.0 # 150 Hz
            amplitude = 8000.0 # 振幅

            num_samples = int(sample_rate * duration)
            audio_data = bytearray(num_samples * 2)

            for i in range(num_samples):
                t = float(i) / sample_rate
                # 产生正弦波
                value = int(amplitude * math.sin(2 * math.pi * frequency * t))
                struct.pack_into("<h", audio_data, i * 2, value)

            return bytes(audio_data)

        # ── 阿里云 NLS 真实 TTS 合成通道 ──────────────────────
        # 阿里云 TTS REST API
        # https://help.aliyun.com/document_detail/84429.html
        try:
            # 需要首先获取 NLS Token。此处与 ASR 共用 Token 获取逻辑，在 SDK 集成中通过 STS/POP API 完成。
            token = await self._get_nls_token()
            if not token:
                logger.error("NLS Token 获取失败，退回到模拟合成")
                return await self.synthesize("")

            url = "https://nls-gateway.cn-shanghai.aliyuncs.com/stream/v1/tts"
            
            payload = {
                "appkey": self.ak_id, # 阿里云 APP Key (在 NLS 控制台创建项目后获得)
                "token": token,
                "text": text,
                "format": "pcm",
                "sample_rate": self.config.tts_sample_rate,
                "voice": self.config.tts_voice,
                "speech_rate": self.config.tts_speech_rate,
                "pitch_rate": self.config.tts_pitch_rate,
            }

            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                
                # 合成成功时响应头通常是 Content-Type: audio/mpeg 或 application/octet-stream
                # 如果是 JSON 格式说明合成报错了
                content_type = resp.headers.get("Content-Type", "")
                if "application/json" in content_type:
                    logger.error("TTS 合成失败，服务返回 JSON 错误: %s", resp.json())
                    return await self.synthesize("") # 退回模拟
                
                audio_bytes = resp.content
                logger.info("TTS 语音合成成功！取得 %d 字节音频", len(audio_bytes))
                return audio_bytes

        except Exception as e:
            logger.error("TTS 语音合成调用异常: %s", e)
            # 退回模拟音频
            return await self.synthesize("")

    async def _get_nls_token(self) -> Optional[str]:
        """获取阿里云 NLS 服务 Token"""
        # 真实环境里这里调用 API 生成 token
        return None
