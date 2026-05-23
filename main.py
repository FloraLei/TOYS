"""
Xiaohuang Server - Main Entry Point

Run with: python -m server.main
Or in Docker: handled by Dockerfile CMD.

Architecture:
- FastAPI for HTTP / WebSocket
- WebSocket endpoint for ESP32 audio streaming
- Character router based on device_id
- Async LLM/ASR/TTS pipelines
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
import yaml
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware

from .characters.loader import CharacterLoader
from .api.chat import ChatRouter
from .api.audio import AudioStreamHandler
from .memory.store import MemoryStore
from .triggers.engine import TriggerEngine
from .notifications.alerts import NotificationService
from .auth import authenticate_device

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动和关闭生命周期"""
    logger.info("=" * 60)
    logger.info("Xiaohuang Server starting...")
    logger.info("=" * 60)
    
    # 加载所有角色配置
    characters_dir = Path(__file__).parent / "characters"
    app.state.characters = CharacterLoader.load_all(characters_dir)
    logger.info(f"Loaded {len(app.state.characters)} characters: "
                f"{list(app.state.characters.keys())}")
    
    # 初始化记忆系统
    app.state.memory = MemoryStore()
    await app.state.memory.connect()
    
    # 初始化触发器引擎
    app.state.triggers = TriggerEngine(characters=app.state.characters)
    
    # 初始化通知服务
    app.state.notifications = NotificationService()
    
    # 启动后台任务
    app.state.daily_status_task = asyncio.create_task(
        run_daily_status_evaluation(app.state)
    )
    
    logger.info("Server ready.")
    
    yield
    
    # 关闭
    logger.info("Server shutting down...")
    app.state.daily_status_task.cancel()
    await app.state.memory.close()


app = FastAPI(
    title="Xiaohuang Server",
    description="A quiet companion that doesn't leave.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    主 WebSocket 端点。
    设备连接后：
    1. 认证 device_id + token
    2. 路由到对应角色
    3. 处理音频流
    """
    await websocket.accept()
    
    try:
        # 首条消息必须是认证
        auth_msg = await websocket.receive_json()
        device_id = auth_msg.get("device_id")
        token = auth_msg.get("token")
        
        device = await authenticate_device(device_id, token)
        if not device:
            await websocket.send_json({"error": "authentication failed"})
            await websocket.close()
            return
        
        character = app.state.characters[device.character]
        logger.info(f"Device {device_id} ({character.id}) connected.")
        
        # 创建音频处理器
        handler = AudioStreamHandler(
            websocket=websocket,
            character=character,
            memory=app.state.memory,
            triggers=app.state.triggers,
            notifications=app.state.notifications,
        )
        
        await handler.run()
        
    except WebSocketDisconnect:
        logger.info(f"Device {device_id} disconnected.")
    except Exception as e:
        logger.exception(f"WebSocket error: {e}")
        await websocket.close()


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/status/{device_id}")
async def device_status(device_id: str):
    """
    设备状态接口。
    注意：只返回抽象指标，绝不返回对话内容。
    """
    status = await app.state.memory.get_daily_status(device_id)
    # 注意：脱敏处理
    return {
        "device_id": device_id,
        "last_seen": status.last_seen,
        "today_message_count": status.message_count,
        "wellness_signal": status.wellness_level,  # "ok" / "watch" / "concern"
        # 不返回具体关键词内容、原始对话等
    }


async def run_daily_status_evaluation(state):
    """
    后台任务：每天凌晨 4 点评估状态、触发通知。
    """
    while True:
        try:
            # 计算下一个凌晨 4 点
            now = asyncio.get_event_loop().time()
            # 实际生产用 datetime + zoneinfo 算
            sleep_seconds = compute_next_4am_seconds()
            await asyncio.sleep(sleep_seconds)
            
            # 对每个设备执行评估
            for char_id, character in state.characters.items():
                await evaluate_device_status(character, state)
        
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.exception(f"Daily status evaluation error: {e}")
            await asyncio.sleep(3600)  # 出错后 1 小时再试


def compute_next_4am_seconds():
    """计算到下一个凌晨 4 点的秒数"""
    from datetime import datetime, timedelta
    now = datetime.now()
    next_4am = now.replace(hour=4, minute=0, second=0, microsecond=0)
    if now >= next_4am:
        next_4am += timedelta(days=1)
    return (next_4am - now).total_seconds()


async def evaluate_device_status(character, state):
    """
    评估单个设备的状态，决定是否通知。
    """
    status = await state.memory.get_recent_status(character.device_id, days=14)
    
    # 检测危险信号
    if status.crisis_keywords > 0:
        await state.notifications.send_alert(
            level="red",
            character=character,
        )
    elif status.persistent_pretend_okay_days >= 14:
        await state.notifications.send_alert(
            level="orange",
            character=character,
        )
    elif status.pretend_okay_days >= 7:
        await state.notifications.send_alert(
            level="yellow",
            character=character,
        )


if __name__ == "__main__":
    uvicorn.run(
        "server.main:app",
        host=os.getenv("SERVER_HOST", "0.0.0.0"),
        port=int(os.getenv("SERVER_PORT", "8000")),
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )
