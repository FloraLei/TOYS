"""
小黄 · 后端主入口

运行 FastAPI 应用并提供 WebSocket 连接，供 ESP32 (xiaozhi-esp32) 接入。
协调音频识别 ASR、对话处理、音频合成 TTS，并提供管理/测试接口。
包含一个内置的凌晨 4 点定时状态聚合协程。
"""

from __future__ import annotations

import asyncio
import base64
import logging
from contextlib import asynccontextmanager
from datetime import datetime, time, date, timedelta
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from pydantic import BaseModel

from server.config import load_config, XiaohuangConfig
from server.storage.database import Database
from server.storage.models import DailyStatus
from server.memory.memory_store import MemoryStore
from server.core.llm_adapter import LLMAdapter
from server.core.conversation import ConversationEngine
from server.monitor.status_monitor import StatusMonitor
from server.monitor.daily_aggregator import DailyAggregator
from server.notifications.notification_manager import NotificationManager
from server.audio.asr_service import AsrService
from server.audio.tts_service import TtsService

# ── 日志配置 ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("xiaohuang.main")

# ── 全局应用状态 ──────────────────────────────────────────
class ApplicationState:
    def __init__(self):
        self.config: XiaohuangConfig = load_config()
        self.db: Optional[Database] = None
        self.memory_store: Optional[MemoryStore] = None
        self.llm_adapter: Optional[LLMAdapter] = None
        self.engine: Optional[ConversationEngine] = None
        self.monitor: Optional[StatusMonitor] = None
        self.aggregator: Optional[DailyAggregator] = None
        self.notifications: Optional[NotificationManager] = None
        self.asr: Optional[AsrService] = None
        self.tts: Optional[TtsService] = None
        
        self.bg_tasks = set()

state = ApplicationState()

# ── 每日凌晨 4 点定时任务 ───────────────────────────────────
async def daily_aggregation_loop():
    """每个小时检查一次是否需要执行凌晨 4 点的聚合"""
    logger.info("每日状态聚合后台任务已启动")
    last_aggregated_date: Optional[str] = None
    
    while True:
        try:
            now_dt = datetime.now()
            # 检查是否到了凌晨 4 点窗口且今天还没有聚合过昨日数据
            if now_dt.hour == state.config.monitor.daily_aggregate_hour and last_aggregated_date != date.today().isoformat():
                logger.info("触发凌晨 4 点例行数据聚合评估")
                # 聚合昨日
                yesterday_str = (date.today() - timedelta(days=1)).isoformat()
                
                if state.aggregator and state.notifications:
                    status = state.aggregator.aggregate_day(yesterday_str)
                    alert_level, reason = state.monitor.evaluate_status(yesterday_str)
                    
                    if alert_level != "none":
                        await state.notifications.send_alert(alert_level, reason)
                    
                    last_aggregated_date = date.today().isoformat()
                    logger.info("例行数据聚合评估已完成: %s", last_aggregated_date)
            
            # 每小时检查一次
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error("每日例行聚合任务出现异常: %s", e, exc_info=True)
            await asyncio.sleep(300) # 发生异常时等待 5 分钟重试

# ── FastAPI 生命周期 ──────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── 初始化组件 ──
    logger.info("正在启动小黄后端系统 v2...")
    cfg = state.config
    
    # 1. 存储层
    state.db = Database(cfg.db_path)
    state.memory_store = MemoryStore(cfg.chroma_dir)
    
    # 2. LLM 与 ASR/TTS
    state.llm_adapter = LLMAdapter(cfg.llm)
    state.asr = AsrService(
        cfg.audio, 
        ali_access_key_id=cfg.audio.ali_access_key_id, 
        ali_access_key_secret=cfg.audio.ali_access_key_secret
    )
    state.tts = TtsService(
        cfg.audio,
        ali_access_key_id=cfg.audio.ali_access_key_id,
        ali_access_key_secret=cfg.audio.ali_access_key_secret
    )
    
    # 3. 对话引擎
    state.engine = ConversationEngine(
        db=state.db,
        memory_store=state.memory_store,
        llm_adapter=state.llm_adapter,
        config=cfg,
    )
    
    # 4. 状态监测与通知系统
    state.monitor = StatusMonitor(db=state.db, config=cfg.monitor)
    state.aggregator = DailyAggregator(db=state.db, status_monitor=state.monitor)
    state.notifications = NotificationManager(db=state.db, config=cfg)
    
    # 启动后台任务评估
    task = asyncio.create_task(daily_aggregation_loop())
    state.bg_tasks.add(task)
    task.add_done_callback(state.bg_tasks.discard)
    
    logger.info("小黄后端系统初始化就绪！")
    
    yield
    
    # ── 释放资源 ──
    logger.info("正在关闭小黄后端系统...")
    # 取消后台任务
    for t in state.bg_tasks:
        t.cancel()
    
    if state.llm_adapter:
        await state.llm_adapter.close()
    if state.db:
        state.db.close()
    
    logger.info("小黄后端已安全关闭。")

app = FastAPI(
    title="小黄 API 服务",
    description="小黄 · 藏在毛绒玩具里的安静小狗后端服务器",
    version="2.0.0",
    lifespan=lifespan,
)

# ── API 数据模型 ──────────────────────────────────────────
class TextInput(BaseModel):
    text: str
    is_last: bool = False

class SensorEvent(BaseModel):
    event: str  # "PICKED_UP" | "TOUCH_HEAD" | "SHAKEN"

# ── HTTP REST 接口 ───────────────────────────────────────
@app.get("/")
async def root():
    """健康检查"""
    memory_available = state.memory_store.available if state.memory_store else False
    return {
        "status": "healthy",
        "name": "Xiaohuang (小黄)",
        "version": "2.0.0",
        "memory_store": "available" if memory_available else "fallback_mode",
        "database_connected": state.db is not None,
    }

@app.post("/api/chat")
async def chat_text(payload: TextInput):
    """文本聊天测试接口（绕过 ASR，直接调用对话引擎，便于测试）"""
    if not state.engine:
        raise HTTPException(status_code=503, detail="服务未就绪")
    
    reply = await state.engine.handle_message(payload.text, is_last_message=payload.is_last)
    return {"user": payload.text, "xiaohuang": reply}

@app.post("/api/sensor")
async def sensor_event(payload: SensorEvent):
    """模拟传感器事件触发"""
    if not state.engine:
        raise HTTPException(status_code=503, detail="服务未就绪")
    
    reply = state.engine.handle_sensor_event(payload.event)
    
    # 顺便更新一下今日 DailyStatus 里的 touch_count (触摸次数计数)
    if payload.event == "TOUCH_HEAD" and state.db:
        today_str = date.today().isoformat()
        status = state.db.get_daily_status(today_str)
        if not status:
            status = DailyStatus(date=today_str, touch_count=1)
        else:
            status.touch_count += 1
        state.db.upsert_daily_status(status)

    return {
        "event": payload.event,
        "xiaohuang_responded": reply is not None,
        "reply": reply or "(沉默)",
    }

@app.post("/api/admin/aggregate")
async def trigger_aggregate(target_date: Optional[str] = None):
    """手动触发数据聚合（供管理员或测试使用）"""
    if not state.aggregator or not state.monitor or not state.notifications:
        raise HTTPException(status_code=503, detail="监测组件未就绪")
    
    agg_date = target_date or (date.today() - timedelta(days=1)).isoformat()
    status = state.aggregator.aggregate_day(agg_date)
    alert_level, reason = state.monitor.evaluate_status(agg_date)
    
    notified = False
    if alert_level != "none":
        notified = await state.notifications.send_alert(alert_level, reason)
        
    return {
        "aggregated_date": agg_date,
        "message_count": status.message_count,
        "word_count": status.total_words,
        "touch_count": status.touch_count,
        "alert_level": alert_level,
        "reason": reason,
        "notified": notified,
    }

@app.get("/api/admin/status_history")
async def get_status_history(days: int = 14):
    """查看近期的状态历史"""
    if not state.db:
        raise HTTPException(status_code=503, detail="数据库未就绪")
    
    history = state.db.get_daily_status_range(days)
    return history

# ── WebSocket 核心服务 ──────────────────────────────────────
@app.websocket("/ws/xiaohuang")
async def websocket_endpoint(websocket: WebSocket):
    """
    ESP32 固件接入端点
    
    支持接收音频流 PCM、上报传感器事件、心跳
    """
    await websocket.accept()
    logger.info("设备已通过 WebSocket 接入: %s", websocket.client)

    audio_buffer = bytearray()
    recording = False

    try:
        while True:
            # 接收 JSON 消息
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "heartbeat":
                # 心跳包处理
                # battery_pct = data.get("battery_pct")
                # uptime_s = data.get("uptime_s")
                await websocket.send_json({"type": "heartbeat_ack", "timestamp": int(datetime.now().timestamp())})

            elif msg_type == "sensor_event":
                event = data.get("event")
                logger.info("收到传感器事件: %s", event)

                if event == "TOUCH_PAW":
                    # 开始录音
                    audio_buffer.clear()
                    recording = True
                    logger.info("录音已开始...")
                
                elif event == "TOUCH_PAW_RELEASE":
                    # 录音结束，触发 ASR + 对话 + TTS 播放
                    if recording and audio_buffer:
                        recording = False
                        logger.info("录音结束，音频长度: %d 字节", len(audio_buffer))
                        
                        await handle_audio_flow(websocket, bytes(audio_buffer))
                        audio_buffer.clear()
                    else:
                        recording = False
                        logger.warning("收到录音结束，但缓冲区无数据或未在录音状态")

                else:
                    # 其他传感器事件 (摸头、摇晃、抱起等)
                    if state.engine and state.tts:
                        reply = state.engine.handle_sensor_event(event)
                        
                        # 如果有回复，触发 TTS 并回传
                        if reply:
                            # 顺便更新 touch_count
                            if event == "TOUCH_HEAD" and state.db:
                                today_str = date.today().isoformat()
                                status = state.db.get_daily_status(today_str)
                                if not status:
                                    status = DailyStatus(date=today_str, touch_count=1)
                                else:
                                    status.touch_count += 1
                                state.db.upsert_daily_status(status)

                            tts_bytes = await state.tts.synthesize(reply)
                            base64_tts = base64.b64encode(tts_bytes).decode("utf-8")
                            
                            # 回传 tts_chunk
                            await websocket.send_json({
                                "type": "tts_chunk",
                                "data": base64_tts,
                                "is_last": True
                            })

            elif msg_type == "audio_chunk":
                # 音频流片段累加
                base64_data = data.get("data", "")
                if base64_data and recording:
                    chunk = base64.b64decode(base64_data)
                    audio_buffer.extend(chunk)

            elif msg_type == "text_input":
                # WebSocket 文本测试通道
                text = data.get("text", "")
                is_last = data.get("is_last", False)
                if text and state.engine and state.tts:
                    logger.info("收到文本输入: %s", text)
                    reply = await state.engine.handle_message(text, is_last_message=is_last)
                    tts_bytes = await state.tts.synthesize(reply)
                    base64_tts = base64.b64encode(tts_bytes).decode("utf-8")
                    
                    await websocket.send_json({
                        "type": "tts_chunk",
                        "data": base64_tts,
                        "is_last": True
                    })

    except WebSocketDisconnect:
        logger.info("设备断开 WebSocket 连接: %s", websocket.client)
    except Exception as e:
        logger.error("WebSocket 连接处理异常: %s", e, exc_info=True)


async def handle_audio_flow(websocket: WebSocket, audio_bytes: bytes):
    """音频全处理链路：ASR 识别 -> 对话判定 -> TTS 播放回传"""
    if not state.asr or not state.engine or not state.tts:
        logger.error("音频服务组件未全部就绪")
        return

    try:
        # 1. 语音识别 (ASR)
        user_text = await state.asr.transcribe(audio_bytes)
        if not user_text.strip():
            logger.info("语音识别结果为空，沉默。")
            return

        # 2. 对话引擎获取回复
        # 检查是否是深夜时段，判断是否为最后一句（默认为最后一句，深夜会提醒你睡吧）
        is_last = (datetime.now().hour >= state.config.trigger.late_night_hour)
        reply = await state.engine.handle_message(user_text, is_last_message=is_last)

        # 3. 语音合成 (TTS)
        tts_bytes = await state.tts.synthesize(reply)
        base64_tts = base64.b64encode(tts_bytes).decode("utf-8")

        # 4. WebSocket 传回设备端播放
        # 发送 ASR 识别结果和 TTS 字节
        await websocket.send_json({
            "type": "tts_chunk",
            "data": base64_tts,
            "is_last": True,
            "asr_text": user_text, # 附带 ASR 识别结果便于调试
        })

    except Exception as e:
        logger.error("音频交互流处理失败: %s", e, exc_info=True)
