"""
小黄 · 配置模块

所有外部服务的 API key、通知目标、运行参数都集中在这里。
部署时通过环境变量或 .env 文件覆盖默认值。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path


# ── 数据目录 ──────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "xiaohuang.db"
CHROMA_DIR = DATA_DIR / "chroma"
BACKUP_DIR = DATA_DIR / "backups"


# ── LLM 配置 ─────────────────────────────────────────────

@dataclass
class LLMConfig:
    # 主用: Claude
    claude_api_key: str = os.getenv("CLAUDE_API_KEY", "")
    claude_model: str = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")
    claude_base_url: str = os.getenv("CLAUDE_BASE_URL", "https://api.anthropic.com")

    # 备用: Qwen (通义千问)
    qwen_api_key: str = os.getenv("QWEN_API_KEY", "")
    qwen_model: str = os.getenv("QWEN_MODEL", "qwen-plus")
    qwen_base_url: str = os.getenv(
        "QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )

    # 生成参数 —— v2 强调极简
    temperature: float = 0.5
    max_tokens: int = 50

    # 当前使用的 LLM ("claude" 或 "qwen")
    active_llm: str = os.getenv("ACTIVE_LLM", "claude")


# ── TTS / ASR 配置 ────────────────────────────────────────

@dataclass
class AudioConfig:
    # 阿里云 TTS
    ali_access_key_id: str = os.getenv("ALI_ACCESS_KEY_ID", "")
    ali_access_key_secret: str = os.getenv("ALI_ACCESS_KEY_SECRET", "")
    tts_voice: str = os.getenv("TTS_VOICE", "zhisiyue")  # 思悦
    tts_speech_rate: int = -150   # 慢一点 (范围 -500 ~ 500)
    tts_pitch_rate: int = -50     # 中低音 (范围 -500 ~ 500)
    tts_sample_rate: int = 16000

    # ASR (SenseVoice / 本地)
    asr_model: str = os.getenv("ASR_MODEL", "sensevoice")


# ── 通知配置 ──────────────────────────────────────────────

@dataclass
class NotificationConfig:
    # Server 酱 (微信推送)
    serverchan_key: str = os.getenv("SERVERCHAN_KEY", "")

    # 阿里云短信
    sms_sign_name: str = os.getenv("SMS_SIGN_NAME", "小黄")
    sms_template_code: str = os.getenv("SMS_TEMPLATE_CODE", "")
    fuyue_phone: str = os.getenv("FUYUE_PHONE", "")

    # 邮件 (红色警报备用通道)
    email_smtp_host: str = os.getenv("EMAIL_SMTP_HOST", "")
    email_smtp_port: int = int(os.getenv("EMAIL_SMTP_PORT", "465"))
    email_sender: str = os.getenv("EMAIL_SENDER", "")
    email_password: str = os.getenv("EMAIL_PASSWORD", "")
    fuyue_email: str = os.getenv("FUYUE_EMAIL", "")


# ── 触发器参数 ────────────────────────────────────────────

@dataclass
class TriggerConfig:
    # 时间触发
    morning_start: int = 6     # 早安窗口开始
    morning_end: int = 10      # 早安窗口结束
    late_night_hour: int = 23  # 深夜阈值

    # 静默触发
    silence_threshold_hours: int = 3   # 多久算"长时间静默"

    # "我们在" 触发
    we_are_here_interval_days: int = 30  # 两次之间至少间隔
    we_are_here_max_count: int = 3       # 总共最多说几次

    # "假装没事" 检测
    pretend_okay_keywords: list = field(default_factory=lambda: [
        "还行", "没事", "还好", "不用", "我能扛", "自己来", "嗯，挺好",
    ])

    # 危机关键词
    crisis_keywords: list = field(default_factory=lambda: [
        "想死", "不想活", "想消失", "撑不下去", "活着没意思",
        "没什么意思", "解脱", "结束这一切",
    ])

    # 事件触发概率
    picked_up_speak_prob: float = 0.3    # 被抱起说话的概率 (70% 沉默)
    head_touch_speak_prob: float = 0.1   # 被摸头说话的概率 (90% 沉默)


# ── 监测参数 ──────────────────────────────────────────────

@dataclass
class MonitorConfig:
    # 每日聚合时间 (凌晨 4 点)
    daily_aggregate_hour: int = 4

    # 黄色预警: 连续 N 天 "假装没事"
    yellow_consecutive_days: int = 7
    yellow_cooldown_days: int = 30

    # 橙色预警: 连续 N 天异常
    orange_consecutive_days: int = 14
    orange_cooldown_days: int = 14

    # 红色预警
    red_cooldown_days: int = 7

    # "假装没事" 统计阈值
    message_count_drop_ratio: float = 0.5   # 低于 30 天均值的比例
    message_length_drop_ratio: float = 0.6  # 平均句长低于 30 天均值的比例


# ── 记忆配置 ──────────────────────────────────────────────

@dataclass
class MemoryConfig:
    # 短期记忆 (LLM 上下文里保留几轮)
    short_term_rounds: int = 10

    # 事实提取: 对话结束后多少分钟触发
    extraction_delay_minutes: int = 5

    # 记忆衰减
    full_weight_months: int = 6       # 6 个月内完整权重
    half_weight_months: int = 12      # 6-12 月降权
    # 超过 12 月: 仅明确问起时返回

    # 向量检索返回条数
    retrieval_top_k: int = 3


# ── WebSocket 配置 ────────────────────────────────────────

@dataclass
class ServerConfig:
    host: str = os.getenv("SERVER_HOST", "0.0.0.0")
    port: int = int(os.getenv("SERVER_PORT", "8765"))
    ws_path: str = "/ws/xiaohuang"


# ── 汇总 ─────────────────────────────────────────────────

@dataclass
class XiaohuangConfig:
    llm: LLMConfig = field(default_factory=LLMConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    notification: NotificationConfig = field(default_factory=NotificationConfig)
    trigger: TriggerConfig = field(default_factory=TriggerConfig)
    monitor: MonitorConfig = field(default_factory=MonitorConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    server: ServerConfig = field(default_factory=ServerConfig)


def load_config() -> XiaohuangConfig:
    """加载配置（支持 .env 文件）"""
    from dotenv import load_dotenv
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    # 重新实例化以读取环境变量
    return XiaohuangConfig()
