"""
回测引擎。

支持两种阈值模式：
  fixed   — 手填固定开仓/平仓价差，适合快速验证
  dynamic — 滚动统计（μ+open_z·σ 开仓，μ+close_z·σ 平仓），
             和实盘策略逻辑完全一致，需要指定 warmup_candles 预热期。
"""
import logging
import math
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

TAKER_FEE_RATE = 0.0005   # 单腿 0.05%，往返 4 腿 = 0.20%


@dataclass
class BacktestTrade:
    strategy: str
    symbol: str
    entry_idx: int
    exit_idx: int
    entry_price_long: float
    entry_price_short: float
    exit_price_long: float
    exit_price_short: float
    size: float
    pnl_usd: float
    pnl_pct: float
    fee_usd: float
    entry_time: str = ""
    exit_time: str = ""
    stop_reason: str = ""
    open_threshold: float = 0.0    # 本笔实际使用的开仓阈值
    close_threshold: float = 0.0   # 本笔实际使用的平仓阈值
    threshold_mode: str = "fixed"  # 'fixed' | 'dynamic'


@dataclass
class BacktestResult:
    trades: list[BacktestTrade] = field(default_factory=list)
    equity_curve: list[float]   = field(default_factory=list)
    metrics: dict               = field(default_factory=dict)
    threshold_stats: dict       = field(default_factory=dict)  # 动态模式下的阈值统计


class BacktestEngine:

    # ── 固定阈值模式（保持向下兼容）────────────────────────────────────

    def run_spread(
        self,
        candles_a: list[dict],
        candles_b: list[dict],
        symbol: str,
        budget_usd: float = 10.0,
        min_spread_pct: float = 0.003,   # 0.3%
        close_spread_pct: float = 0.001, # 0.1%
        max_loss_pct: float = 0.10,
        exchange_a: str = "exchange_a",
        exchange_b: str = "exchange_b",
    ) -> BacktestResult:
        return self._run(
            candles_a, candles_b, symbol,
            budget_usd=budget_usd,
            max_loss_pct=max_loss_pct,
            exchange_a=exchange_a, exchange_b=exchange_b,
            mode="fixed",
            fixed_open=min_spread_pct,
            fixed_close=close_spread_pct,
        )

    # ── 动态阈值模式 ───────────────────────────────────────────────────

    def run_spread_dynamic(
        self,
        candles_a: list[dict],
        candles_b: list[dict],
        symbol: str,
        budget_usd: float = 10.0,
        max_loss_pct: float = 0.10,
        exchange_a: str = "exchange_a",
        exchange_b: str = "exchange_b",
        open_z: float  = 2.0,    # 开仓：μ + open_z·σ
        close_z: float = 0.5,    # 平仓：μ + close_z·σ
        warmup_candles: int = 168,  # 预热期（默认 168 根 1h K 线 = 7 天）
        round_trip_fee_pct: float = 0.002,  # 往返手续费下限
    ) -> BacktestResult:
        return self._run(
            candles_a, candles_b, symbol,
            budget_usd=budget_usd,
            max_loss_pct=max_loss_pct,
            exchange_a=exchange_a, exchange_b=exchange_b,
            mode="dynamic",
            open_z=open_z, close_z=close_z,
            warmup_candles=warmup_candles,
            round_trip_fee_pct=round_trip_fee_pct,
        )

    # ── 核心逻辑 ───────────────────────────────────────────────────────

    def _run(
        self,
        candles_a, candles_b, symbol,
        budget_usd, max_loss_pct,
        exchange_a, exchange_b,
        mode="fixed",
        # fixed 模式参数
        fixed_open=0.003, fixed_close=0.001,
        # dynamic 模式参数
        open_z=2.0, close_z=0.5,
        warmup_candles=168, round_trip_fee_pct=0.002,
    ) -> BacktestResult:

        n = min(len(candles_a), len(candles_b))
        result = BacktestResult()
        equity = budget_usd
        in_trade = False
        trade_entry = {}

        # 固定字母顺序：与 spread_stats 保持一致，避免方向随参数顺序变化
        # spread[i] = (price_second_alpha - price_first_alpha) / price_first_alpha
        # 正值 = 字母序靠后的所更贵，负值 = 靠前的所更贵
        if exchange_a <= exchange_b:
            candles_first, candles_second = candles_a, candles_b
        else:
            candles_first, candles_second = candles_b, candles_a

        spreads = []
        for i in range(n):
            p1 = candles_first[i]["close"]
            p2 = candles_second[i]["close"]
            spreads.append((p2 - p1) / p1 if p1 > 0 else 0.0)

        open_thresholds_used  = []
        close_thresholds_used = []

        for i in range(1, n):
            p_first  = candles_first[i]["close"]
            p_second = candles_second[i]["close"]
            if p_first <= 0 or p_second <= 0:
                result.equity_curve.append(equity)
                continue

            # ── 计算当前开平仓阈值 ────────────────────────────────────
            if mode == "dynamic":
                window = spreads[max(0, i - warmup_candles): i]
                if len(window) < warmup_candles:
                    result.equity_curve.append(equity)
                    continue
                mu    = sum(window) / len(window)
                var   = sum((x - mu) ** 2 for x in window) / len(window)
                sigma = math.sqrt(var) if var > 0 else 0.0
                # 正方向（靠前所便宜）：spread > μ + z·σ
                open_thr_pos  = max(mu + open_z  * sigma, round_trip_fee_pct)
                close_thr_pos = max(mu + close_z * sigma, 0.0)
                # 负方向（靠后所便宜）：spread < μ - z·σ
                open_thr_neg  = max(-(mu - open_z  * sigma), round_trip_fee_pct)
                close_thr_neg = max(-(mu - close_z * sigma), 0.0)
                threshold_mode = "dynamic"
            else:
                open_thr_pos = open_thr_neg = fixed_open
                close_thr_pos = close_thr_neg = fixed_close
                threshold_mode = "fixed"

            spread = spreads[i]

            if not in_trade:
                direction = None
                if spread >= open_thr_pos:
                    # 靠前所便宜 → 做多靠前所，做空靠后所
                    direction     = "long_first"
                    open_thr_use  = open_thr_pos
                    close_thr_use = close_thr_pos
                elif spread <= -open_thr_neg:
                    # 靠后所便宜 → 做多靠后所，做空靠前所
                    direction     = "long_second"
                    open_thr_use  = open_thr_neg
                    close_thr_use = close_thr_neg

                if direction:
                    if direction == "long_first":
                        p_long, p_short = p_first, p_second
                    else:
                        p_long, p_short = p_second, p_first

                    size = budget_usd / p_long
                    fee_open = (p_long + p_short) * size * TAKER_FEE_RATE
                    trade_entry = {
                        "entry_idx":         i,
                        "entry_price_long":  p_long,
                        "entry_price_short": p_short,
                        "size":              size,
                        "fee_open":          fee_open,
                        "direction":         direction,
                        "entry_time":        candles_first[i].get("datetime", ""),
                        "open_threshold":    open_thr_use,
                        "close_threshold":   close_thr_use,
                        "threshold_mode":    threshold_mode,
                    }
                    in_trade = True
                    open_thresholds_used.append(open_thr_use)

            else:
                direction = trade_entry["direction"]
                if direction == "long_first":
                    p_long, p_short = p_first, p_second
                else:
                    p_long, p_short = p_second, p_first

                entry_long  = trade_entry["entry_price_long"]
                entry_short = trade_entry["entry_price_short"]
                size        = trade_entry["size"]

                pnl_long  = (p_long  - entry_long)  * size
                pnl_short = (entry_short - p_short) * size
                total_pnl = pnl_long + pnl_short
                pnl_pct   = total_pnl / (entry_long * size)

                fee_close = (p_long + p_short) * size * TAKER_FEE_RATE
                total_fee = trade_entry["fee_open"] + fee_close

                close_thr_trade = trade_entry["close_threshold"]
                # 平仓：价差回归均值方向
                if direction == "long_first":
                    # 开仓时 spread 偏高，等价差回落
                    should_close = spread <= close_thr_trade or pnl_pct <= -max_loss_pct
                else:
                    # 开仓时 spread 偏低（负），等价差回升
                    should_close = spread >= -close_thr_trade or pnl_pct <= -max_loss_pct

                if should_close:
                    net_pnl = total_pnl - total_fee
                    equity += net_pnl
                    net_pnl_pct = net_pnl / (entry_long * size)  # 与 pnl_usd 口径一致（扣费后）
                    close_thresholds_used.append(close_thr_trade)
                    result.trades.append(BacktestTrade(
                        strategy="spread",
                        symbol=symbol,
                        entry_idx=trade_entry["entry_idx"],
                        exit_idx=i,
                        entry_price_long=entry_long,
                        entry_price_short=entry_short,
                        exit_price_long=p_long,
                        exit_price_short=p_short,
                        size=size,
                        pnl_usd=round(net_pnl, 6),
                        pnl_pct=round(net_pnl_pct * 100, 4),
                        fee_usd=round(total_fee, 6),
                        entry_time=trade_entry["entry_time"],
                        exit_time=candles_first[i].get("datetime", ""),
                        stop_reason="止损" if pnl_pct <= -max_loss_pct else "价差收敛",
                        open_threshold=round(trade_entry["open_threshold"] * 100, 5),
                        close_threshold=round(close_thr_trade * 100, 5),
                        threshold_mode=trade_entry["threshold_mode"],
                    ))
                    in_trade = False

            result.equity_curve.append(equity)

        result.metrics = _calc_metrics(result.trades, budget_usd)

        if mode == "dynamic" and open_thresholds_used:
            result.threshold_stats = {
                "mode": "dynamic",
                "open_z": open_z, "close_z": close_z,
                "warmup_candles": warmup_candles,
                "avg_open_threshold_pct":  round(sum(open_thresholds_used)  / len(open_thresholds_used)  * 100, 5),
                "avg_close_threshold_pct": round(sum(close_thresholds_used) / len(close_thresholds_used) * 100, 5) if close_thresholds_used else 0,
            }
        else:
            result.threshold_stats = {
                "mode": "fixed",
                "open_threshold_pct":  round(fixed_open  * 100, 5),
                "close_threshold_pct": round(fixed_close * 100, 5),
            }

        return result


def _calc_metrics(trades: list[BacktestTrade], initial_equity: float) -> dict:
    if not trades:
        return {k: 0 for k in [
            "total_trades", "win_rate", "net_pnl_usd", "total_return_pct",
            "max_drawdown_pct", "sharpe_ratio", "profit_factor", "total_fee_usd",
        ]}

    wins       = [t for t in trades if t.pnl_usd > 0]
    losses     = [t for t in trades if t.pnl_usd <= 0]
    net_pnl    = sum(t.pnl_usd for t in trades)
    total_fee  = sum(t.fee_usd for t in trades)
    win_pnl    = sum(t.pnl_usd for t in wins)
    loss_pnl   = abs(sum(t.pnl_usd for t in losses))

    # 最大回撤
    equity = initial_equity
    peak = equity
    max_dd = 0.0
    for t in trades:
        equity += t.pnl_usd
        peak = max(peak, equity)
        dd = (peak - equity) / peak
        max_dd = max(max_dd, dd)

    # 简化夏普（假设无风险利率为 0，以逐笔收益率计算）
    rets = [t.pnl_pct for t in trades]
    avg_ret = sum(rets) / len(rets)
    std_ret = math.sqrt(sum((r - avg_ret) ** 2 for r in rets) / len(rets)) if len(rets) > 1 else 0
    sharpe = (avg_ret / std_ret * math.sqrt(len(rets))) if std_ret > 0 else 0

    return {
        "total_trades":      len(trades),
        "win_rate":          round(len(wins) / len(trades) * 100, 2),
        "net_pnl_usd":       round(net_pnl, 4),
        "total_return_pct":  round(net_pnl / initial_equity * 100, 4),
        "max_drawdown_pct":  round(max_dd * 100, 4),
        "sharpe_ratio":      round(sharpe, 4),
        "profit_factor":     round(win_pnl / loss_pnl, 4) if loss_pnl > 0 else 999.0,
        "total_fee_usd":     round(total_fee, 4),
        "dynamic_trades":    sum(1 for t in trades if t.threshold_mode == "dynamic"),
        "fixed_trades":      sum(1 for t in trades if t.threshold_mode == "fixed"),
    }


backtest_engine = BacktestEngine()
