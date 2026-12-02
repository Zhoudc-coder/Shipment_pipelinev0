"""时间解析 / 格式化 / 时区 + 自动模式时间范围（方案 A）。

自动模式时间范围规则（业务已确认，方案 A，防缺失优先）：
- start = floor(上次 upload_end_time → 分钟)，左闭。
- end   = now（精确到秒），右闭。
- 无历史（第一次合并）→ 返回 None，由上层弹窗手选起止。
- 副作用：相邻两次合并重叠「上次结束所在那一分钟」，在查重关闭时可能重复，
  这是「防缺失优先」的直接结果，业务接受。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")

# 兼容分钟精度与秒精度两种存储格式
_DT_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M")

_MINUTE_FMT = "%Y-%m-%d %H:%M"
_SECOND_FMT = "%Y-%m-%d %H:%M:%S"


def now_local(tz: ZoneInfo | str = SHANGHAI) -> datetime:
    tz = ZoneInfo(tz) if isinstance(tz, str) else tz
    return datetime.now(tz)


def parse_dt(text: str, tz: ZoneInfo | str = SHANGHAI) -> datetime | None:
    """解析 'YYYY-MM-DD HH:MM' 或 'YYYY-MM-DD HH:MM:SS'，返回带时区 datetime。

    无法解析返回 None（不抛异常，由调用方决定是否失败）。
    """
    if not text:
        return None
    text = text.strip()
    tz = ZoneInfo(tz) if isinstance(tz, str) else tz
    for fmt in _DT_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tz)
            return dt
        except ValueError:
            continue
    return None


def floor_to_minute(dt: datetime) -> datetime:
    """向下取整到分钟（秒/微秒归零）。"""
    return dt.replace(second=0, microsecond=0)


def format_minute(dt: datetime) -> str:
    return dt.strftime(_MINUTE_FMT)


def format_second(dt: datetime) -> str:
    return dt.strftime(_SECOND_FMT)


def format_iso(dt: datetime) -> str:
    """ISO8601 带时区（用于 manifest.created_at）。"""
    return dt.isoformat()


def compute_auto_range(last_upload_end: str | None,
                       now: datetime | None = None,
                       tz: ZoneInfo | str = SHANGHAI) -> tuple[str, str] | None:
    """自动模式时间范围（方案 A）。

    返回 (start, end)：
      - start 格式 "%Y-%m-%d %H:%M"（floor 到分钟，左闭）
      - end   格式 "%Y-%m-%d %H:%M:%S"（精确到秒，右闭）
    无历史（last_upload_end 为空或无法解析）→ 返回 None（第一次合并）。
    """
    tz = ZoneInfo(tz) if isinstance(tz, str) else tz
    if now is None:
        now = datetime.now(tz)
    if not last_upload_end:
        return None
    last_dt = parse_dt(last_upload_end, tz)
    if last_dt is None:
        return None
    start = floor_to_minute(last_dt.astimezone(tz))
    end = now.astimezone(tz)
    return format_minute(start), format_second(end)


def parse_filename_date(stem: str, tz: ZoneInfo | str = SHANGHAI) -> datetime | None:
    """文件名日期：优先 -YYMMDD-，其次任意 6 位数字（年份按 20YY）。解析失败返回 None。"""
    m = re.search(r"-(\d{6})-", stem)
    if not m:
        m = re.search(r"(\d{6})", stem)
    if not m:
        return None
    s = m.group(1)
    try:
        year = 2000 + int(s[:2])
        month, day = int(s[2:4]), int(s[4:6])
        return datetime(year, month, day, tzinfo=ZoneInfo(tz) if isinstance(tz, str) else tz)
    except (ValueError, IndexError):
        return None


def upload_time_from_mtime(mtime: float) -> datetime:
    """mtime → 本地上传时间（秒精度），用于筛选。"""
    return datetime.fromtimestamp(mtime, tz=SHANGHAI)


def in_range(dt: datetime, start: datetime, end: datetime) -> bool:
    """左右闭区间判定：start <= dt <= end。"""
    return start <= dt <= end


def add_seconds(dt: datetime, seconds: int) -> datetime:
    return dt + timedelta(seconds=seconds)
