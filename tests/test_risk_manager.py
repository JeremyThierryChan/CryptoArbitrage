"""
风险管理单元测试：止损、P&L 方向、max_notional_usd 上限。
这些测试不依赖 ccxt / sqlalchemy，纯逻辑验证。
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ── check_loss 的纯函数版本（与 risk_manager.py 逻辑一致）─────────────────

def check_loss(entry_long, entry_short, cur_long, cur_short, size, max_loss_pct=0.10):
    pnl_long  = (cur_long  - entry_long)  * size
    pnl_short = (entry_short - cur_short) * size
    total_pnl = pnl_long + pnl_short
    notional  = entry_long * size
    if notional <= 0:
        return False, 0.0
    pnl_pct = total_pnl / notional
    return pnl_pct <= -max_loss_pct, pnl_pct


def test_neutral_position():
    stop, pnl = check_loss(100, 100, 102, 102, 1.0)
    assert pnl == 0.0
    assert not stop


def test_profit():
    # 开仓：long@100 short@101，收敛后 both@100.5
    stop, pnl = check_loss(100, 101, 100.5, 100.5, 1.0)
    assert abs(pnl - 0.01) < 1e-9   # +1%
    assert not stop


def test_stop_triggered():
    stop, pnl = check_loss(100, 100, 90, 90, 1.0, max_loss_pct=0.10)
    assert stop
    assert abs(pnl - (-0.10)) < 1e-9


def test_zero_notional():
    stop, pnl = check_loss(100, 100, 90, 90, 0.0)
    assert not stop
    assert pnl == 0.0


# ── max_notional_usd 上限逻辑（与 risk_manager.compute_position_size 一致）──

def compute_size(balance, size_pct, price, max_notional=0.0):
    notional = balance * size_pct
    capped = False
    if max_notional > 0 and notional > max_notional:
        notional = max_notional
        capped = True
    return notional / price, notional, capped


def test_no_cap():
    size, notional, capped = compute_size(10000, 0.10, 50000, max_notional=0)
    assert abs(notional - 1000.0) < 1e-9
    assert not capped


def test_cap_applied():
    size, notional, capped = compute_size(10000, 0.10, 50000, max_notional=500)
    assert abs(notional - 500.0) < 1e-9
    assert capped
    assert abs(size - 500.0 / 50000.0) < 1e-9


def test_cap_not_needed():
    # balance × pct < max_notional → cap 不生效
    size, notional, capped = compute_size(1000, 0.10, 50000, max_notional=5000)
    assert abs(notional - 100.0) < 1e-9
    assert not capped
