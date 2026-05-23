"""
小黄 · 时间工具

判断当前是早上/深夜/凌晨等时段，
以及计算两个时间点之间的天数差。
"""

from datetime import datetime, date, timedelta
from typing import Optional


def now() -> datetime:
    """当前时间"""
    return datetime.now()


def today() -> str:
    """今天的日期字符串 YYYY-MM-DD"""
    return date.today().isoformat()


def is_morning(hour: Optional[int] = None, start: int = 6, end: int = 10) -> bool:
    """是否在早安时间窗口（默认 6:00-10:00）"""
    h = hour if hour is not None else now().hour
    return start <= h < end


def is_late_night(hour: Optional[int] = None, threshold: int = 23) -> bool:
    """是否是深夜（默认 23:00 之后）"""
    h = hour if hour is not None else now().hour
    return h >= threshold


def is_early_morning(hour: Optional[int] = None) -> bool:
    """是否是凌晨（0:00-5:59）"""
    h = hour if hour is not None else now().hour
    return 0 <= h < 6


def days_since(dt: Optional[datetime]) -> int:
    """距离给定时间过了多少天。如果 dt 为 None，返回一个很大的数"""
    if dt is None:
        return 9999
    delta = now() - dt
    return delta.days


def days_since_str(dt_str: str) -> int:
    """距离给定日期字符串过了多少天"""
    if not dt_str:
        return 9999
    try:
        dt = datetime.fromisoformat(dt_str)
        return days_since(dt)
    except (ValueError, TypeError):
        return 9999


def hours_since(dt: Optional[datetime]) -> float:
    """距离给定时间过了多少小时"""
    if dt is None:
        return 9999.0
    delta = now() - dt
    return delta.total_seconds() / 3600.0


def same_day(dt: Optional[datetime]) -> bool:
    """给定时间是否是今天"""
    if dt is None:
        return False
    return dt.date() == date.today()


def format_date(dt: datetime) -> str:
    """格式化为 YYYY-MM-DD"""
    return dt.date().isoformat()


def parse_datetime(s: str) -> Optional[datetime]:
    """安全解析 ISO 格式的时间字符串"""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return None
