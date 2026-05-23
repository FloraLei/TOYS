"""
小黄 · 文本分析工具

关键词检测、字数统计、禁忌词过滤。
所有分析都是轻量的字符串操作，不依赖外部 NLP 库。
"""

from __future__ import annotations

import re
from typing import Optional


# ── 关键词列表 ────────────────────────────────────────────

# "假装没事" 关键词
PRETEND_OKAY_KEYWORDS = [
    "还行", "没事", "还好", "不用", "我能扛", "自己来", "嗯，挺好",
]

# 危机关键词
CRISIS_KEYWORDS = [
    "想死", "不想活", "想消失", "撑不下去", "活着没意思",
    "没什么意思", "解脱", "结束这一切",
]

# 负面词（用于统计，不触发特定行为）
NEGATIVE_KEYWORDS = [
    "累", "烦", "难", "不想", "没劲", "无聊", "焦虑", "压力",
    "失眠", "头疼", "受不了", "崩溃",
]

# 小黄绝对不能说的话（后处理过滤）
FORBIDDEN_PATTERNS = [
    r"我理解你的感受",
    r"听起来你",
    r"你想聊聊吗",
    r"我能帮你",
    r"加油",
    r"挺住",
    r"会好起来",
    r"会好的",
    r"你应该",
    r"你需要",
    r"^为什么",          # 追问开头
    r"上次你说",
    r"那次你",
    r"你之前提到",
    r"已经.*天了",       # 计算日期
    r"已经.*个月",
    r"已经.*年",
    r"[！!]",           # 感叹号
]

# 需要触发被动记忆检索的关键词模式
RETRIEVAL_TRIGGER_PATTERNS = [
    r"你还记得",
    r"你记得",
    r"上次.*说",
    r"我之前说过",
    r"那个.*是什么",
    r"我说过的",
]


# ── 检测函数 ──────────────────────────────────────────────

def contains_any(text: str, keywords: list[str]) -> bool:
    """文本中是否包含任一关键词"""
    return any(kw in text for kw in keywords)


def count_keywords(text: str, keywords: list[str]) -> int:
    """统计关键词出现次数"""
    return sum(1 for kw in keywords if kw in text)


def is_pretend_okay(text: str) -> bool:
    """检测是否在"假装没事" """
    return contains_any(text, PRETEND_OKAY_KEYWORDS)


def is_crisis(text: str) -> bool:
    """检测是否有危机信号"""
    return contains_any(text, CRISIS_KEYWORDS)


def needs_retrieval(text: str) -> bool:
    """检测是否需要触发记忆检索"""
    return any(re.search(p, text) for p in RETRIEVAL_TRIGGER_PATTERNS)


def count_words(text: str) -> int:
    """统计中文字数（去掉标点和空格）"""
    # 中文字符 + 英文单词
    chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', text))
    english_words = len(re.findall(r'[a-zA-Z]+', text))
    return chinese_chars + english_words


# ── 后处理 ────────────────────────────────────────────────

def remove_emoji(text: str) -> str:
    """去除 emoji"""
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"
        "\U0001F300-\U0001F5FF"
        "\U0001F680-\U0001F6FF"
        "\U0001F1E0-\U0001F1FF"
        "\U00002702-\U000027B0"
        "\U000024C2-\U0001F251"
        "]+",
        flags=re.UNICODE,
    )
    return emoji_pattern.sub("", text)


def has_forbidden_pattern(text: str) -> bool:
    """检查回复是否包含禁忌模式"""
    return any(re.search(p, text) for p in FORBIDDEN_PATTERNS)


def post_process_response(text: str, max_length: int = 50) -> str:
    """
    小黄回复的后处理

    1. 检查禁忌词 → 命中则回退到"嗯。"
    2. 去除 emoji
    3. 截断过长回复（保留到第一个句号）
    4. 去掉感叹号
    """
    # 禁忌词检查
    if has_forbidden_pattern(text):
        return "嗯。"

    # 去 emoji
    text = remove_emoji(text)

    # 替换感叹号为句号
    text = text.replace("！", "。").replace("!", "。")

    # 长度检查
    if len(text) > max_length:
        # 尝试截断到第一个句号
        idx = text.find("。")
        if 0 < idx < max_length:
            text = text[: idx + 1]
        else:
            text = "嗯。"

    return text.strip()


# ── 统计辅助 ──────────────────────────────────────────────

def analyze_user_text(text: str) -> dict:
    """
    分析单条用户文本，返回统计摘要

    Returns:
        {
            "word_count": int,
            "negative_count": int,
            "pretend_okay_count": int,
            "crisis_count": int,
            "is_crisis": bool,
            "is_pretend_okay": bool,
            "needs_retrieval": bool,
        }
    """
    return {
        "word_count": count_words(text),
        "negative_count": count_keywords(text, NEGATIVE_KEYWORDS),
        "pretend_okay_count": count_keywords(text, PRETEND_OKAY_KEYWORDS),
        "crisis_count": count_keywords(text, CRISIS_KEYWORDS),
        "is_crisis": is_crisis(text),
        "is_pretend_okay": is_pretend_okay(text),
        "needs_retrieval": needs_retrieval(text),
    }
