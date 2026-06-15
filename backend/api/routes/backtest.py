from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from backend.backtesting.data_fetcher import data_fetcher
from backend.backtesting.engine import backtest_engine

router = APIRouter(prefix="/backtest", tags=["backtest"])


class BacktestRequest(BaseModel):
    strategy: str = "spread"
    symbol: str = "BTC/USDT:USDT"
    exchange_a: str = "binance"
    exchange_b: str = "okx"
    timeframe: str = "1h"
    since: str = "2024-01-01T00:00:00"
    budget_usd: float = 10.0
    max_loss_pct: float = 0.10
    # ── 固定阈值参数 ──────────────────────────────────────────
    use_dynamic_thresholds: bool = False
    min_spread_pct: float = 0.003    # 固定模式：开仓阈值（0.3%）
    close_spread_pct: float = 0.001  # 固定模式：平仓阈值（0.1%）
    # ── 动态阈值参数 ──────────────────────────────────────────
    open_z: float = 2.0              # 开仓：μ + open_z·σ
    close_z: float = 0.5             # 平仓：μ + close_z·σ
    warmup_candles: Optional[int] = None  # None = 自动按 timeframe 计算 7 天


# 各 timeframe 对应 7 天的 K 线根数
_WARMUP_MAP = {
    "1m": 10080, "5m": 2016, "15m": 672,
    "1h": 168,   "4h": 42,   "1d": 7,
}


@router.post("/run")
async def run_backtest(req: BacktestRequest):
    if req.strategy != "spread":
        raise HTTPException(status_code=400, detail="当前回测引擎仅支持 spread 策略")

    try:
        since_dt = datetime.fromisoformat(req.since)
    except ValueError:
        raise HTTPException(status_code=400, detail="since 格式错误，请使用 ISO 格式")

    candles_a, candles_b = await _fetch_both(req, since_dt)

    if req.use_dynamic_thresholds:
        warmup = req.warmup_candles or _WARMUP_MAP.get(req.timeframe, 168)
        result = backtest_engine.run_spread_dynamic(
            candles_a, candles_b, req.symbol,
            budget_usd=req.budget_usd,
            max_loss_pct=req.max_loss_pct,
            exchange_a=req.exchange_a,
            exchange_b=req.exchange_b,
            open_z=req.open_z,
            close_z=req.close_z,
            warmup_candles=warmup,
        )
    else:
        result = backtest_engine.run_spread(
            candles_a, candles_b, req.symbol,
            budget_usd=req.budget_usd,
            min_spread_pct=req.min_spread_pct,
            close_spread_pct=req.close_spread_pct,
            max_loss_pct=req.max_loss_pct,
            exchange_a=req.exchange_a,
            exchange_b=req.exchange_b,
        )

    return {
        "metrics": result.metrics,
        "threshold_stats": result.threshold_stats,
        "trades": [
            {
                "entry_time":         t.entry_time,
                "exit_time":          t.exit_time,
                "entry_price_long":   t.entry_price_long,
                "entry_price_short":  t.entry_price_short,
                "exit_price_long":    t.exit_price_long,
                "exit_price_short":   t.exit_price_short,
                "pnl_usd":            t.pnl_usd,
                "pnl_pct":            t.pnl_pct,
                "fee_usd":            t.fee_usd,
                "stop_reason":        t.stop_reason,
                "open_threshold":     t.open_threshold,
                "close_threshold":    t.close_threshold,
                "threshold_mode":     t.threshold_mode,
            }
            for t in result.trades
        ],
        "equity_curve": result.equity_curve[::max(1, len(result.equity_curve) // 500)],
    }


async def _fetch_both(req: BacktestRequest, since_dt: datetime):
    candles_a = await data_fetcher.fetch_ohlcv(req.exchange_a, req.symbol, req.timeframe, since_dt)
    candles_b = await data_fetcher.fetch_ohlcv(req.exchange_b, req.symbol, req.timeframe, since_dt)
    if not candles_a or not candles_b:
        raise HTTPException(status_code=404, detail="无法获取历史数据，请检查交易对名称和时间范围")
    return candles_a, candles_b
