"""
行情数据新鲜度：TICKER_STALE_SECS 阈值逻辑验证。
"""
import sys
import os
import time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unittest.mock import patch
from datetime import datetime, timezone


TICKER_STALE_SECS = 30


def _is_fresh(ticker_ts: dict, exchange: str, symbol: str) -> bool:
    ts = ticker_ts.get(exchange, {}).get(symbol, 0)
    return (datetime.now(timezone.utc).timestamp() - ts) <= TICKER_STALE_SECS


def test_fresh_ticker():
    ts = {
        "binance": {"BTC/USDT:USDT": datetime.now(timezone.utc).timestamp()}
    }
    assert _is_fresh(ts, "binance", "BTC/USDT:USDT")


def test_stale_ticker():
    ts = {
        "binance": {"BTC/USDT:USDT": datetime.now(timezone.utc).timestamp() - 60}
    }
    assert not _is_fresh(ts, "binance", "BTC/USDT:USDT")


def test_missing_exchange():
    ts = {}
    assert not _is_fresh(ts, "binance", "BTC/USDT:USDT")


def test_missing_symbol():
    ts = {"binance": {}}
    assert not _is_fresh(ts, "binance", "ETH/USDT:USDT")


def test_exactly_at_boundary():
    ts = {
        "binance": {"BTC/USDT:USDT": datetime.now(timezone.utc).timestamp() - TICKER_STALE_SECS}
    }
    # 恰好等于阈值 → 视为新鲜（<=）
    assert _is_fresh(ts, "binance", "BTC/USDT:USDT")
