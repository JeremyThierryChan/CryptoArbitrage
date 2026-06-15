"""
资金费率策略时间判断：
- secs_to_funding 必须在 [0, FUNDING_WINDOW_SECONDS]
- naive datetime 与 aware datetime 比较不应抛出 TypeError
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import datetime, timezone, timedelta


FUNDING_WINDOW_SECONDS = 3600  # 1h


def _secs_to_funding(nft: datetime, now: datetime) -> float:
    """
    计算距下次资金费率结算的秒数。
    若 nft 为 naive datetime，补充 UTC tzinfo 再比较。
    """
    if nft.tzinfo is None:
        nft = nft.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (nft - now).total_seconds()


def test_naive_aware_no_error():
    naive = datetime(2024, 1, 1, 8, 0, 0)
    aware = datetime.now(timezone.utc)
    # 应不抛出 TypeError
    result = _secs_to_funding(naive, aware)
    assert isinstance(result, float)


def test_within_window():
    now = datetime.now(timezone.utc)
    nft = now + timedelta(minutes=30)
    secs = _secs_to_funding(nft, now)
    assert 0 < secs <= FUNDING_WINDOW_SECONDS


def test_outside_window_future():
    now = datetime.now(timezone.utc)
    nft = now + timedelta(hours=2)
    secs = _secs_to_funding(nft, now)
    assert secs > FUNDING_WINDOW_SECONDS


def test_past_funding_time():
    now = datetime.now(timezone.utc)
    nft = now - timedelta(minutes=10)
    secs = _secs_to_funding(nft, now)
    assert secs < 0


def test_exactly_at_window_boundary():
    now = datetime.now(timezone.utc)
    nft = now + timedelta(seconds=FUNDING_WINDOW_SECONDS)
    secs = _secs_to_funding(nft, now)
    assert abs(secs - FUNDING_WINDOW_SECONDS) < 1.0
