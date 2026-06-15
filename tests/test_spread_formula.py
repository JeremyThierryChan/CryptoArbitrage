"""
价差公式验证：(高价 - 低价) / min(高价, 低价) × 100
无论哪边更高，分母始终是较小价格。
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def spread_pct(price_a: float, price_b: float) -> float:
    hi, lo = (price_a, price_b) if price_a >= price_b else (price_b, price_a)
    return (hi - lo) / lo * 100


def test_spread_positive_direction():
    # binance=100, bybit=101 → spread = 1/100 = 1%
    assert abs(spread_pct(100, 101) - 1.0) < 1e-9


def test_spread_reversed_direction():
    # 反向传参，结果相同
    assert abs(spread_pct(101, 100) - 1.0) < 1e-9


def test_spread_equal_prices():
    assert spread_pct(100, 100) == 0.0


def test_spread_denominator_is_min():
    # (102 - 100) / 100 = 2%, 不是 (102-100)/102 ≈ 1.96%
    result = spread_pct(100, 102)
    assert abs(result - 2.0) < 1e-9


def test_spread_large_diff():
    # BTC example: 60000 vs 60300 → 300/60000 = 0.5%
    assert abs(spread_pct(60000, 60300) - 0.5) < 1e-6
