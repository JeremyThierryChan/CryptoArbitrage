from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, delete
from backend.database.db import get_db
from backend.database.models import ArbitrageTrade, ArbitrageStatus
from backend.strategies.runner import runner
from backend.core.market_data import market_data
from backend.core.risk_manager import risk_manager

router = APIRouter(prefix="/positions", tags=["positions"])


class ForceCloseRequest(BaseModel):
    trade_id: int


@router.post("/close")
async def force_close_position(body: ForceCloseRequest):
    """强制平仓指定 trade_id 的仓位"""
    result = await runner.force_close(body.trade_id)
    if not result.get("success"):
        raise HTTPException(status_code=404, detail=result.get("error", "平仓失败"))
    return result


@router.post("/close-all")
async def force_close_all():
    """强制平掉所有活跃仓位"""
    trade_ids = [t["id"] for positions in runner._active_trades.values() for t in positions]
    if not trade_ids:
        return {"closed": 0, "results": []}

    results = []
    for tid in trade_ids:
        result = await runner.force_close(tid)
        results.append({"trade_id": tid, **result})

    ok  = sum(1 for r in results if r.get("success"))
    return {"closed": ok, "total": len(results), "results": results}


@router.get("/active")
async def get_active_positions():
    """返回所有活跃仓位及实时盈亏（列表）"""
    trades = runner._active_trades
    if not trades:
        return []

    positions = []
    for trade in (t for slot in trades.values() for t in slot):
        symbol   = trade["symbol"]
        ex_long  = trade["exchange_long"]
        ex_short = trade["exchange_short"]

        current_long  = market_data.get_bid(ex_long,  symbol) or 0
        current_short = market_data.get_ask(ex_short, symbol) or 0

        if current_long and current_short:
            _, pnl_pct_raw = risk_manager.check_loss(
                trade["entry_price_long"], trade["entry_price_short"],
                current_long, current_short, trade["position_size"]
            )
            pnl_pct = round(pnl_pct_raw * 100, 3)
            pnl_usd = round(pnl_pct_raw * (trade.get("notional_value") or 0), 4)
        else:
            pnl_pct = None   # 暂无实时行情
            pnl_usd = None

        positions.append({
            "trade_id":           trade["id"],
            "strategy":           trade["strategy"],
            "symbol":             symbol,
            "exchange_long":      ex_long,
            "exchange_short":     ex_short,
            "entry_price_long":   trade["entry_price_long"],
            "entry_price_short":  trade["entry_price_short"],
            "current_price_long": current_long or None,
            "current_price_short":current_short or None,
            "position_size":      trade["position_size"],
            "pnl_pct":            pnl_pct,
            "pnl_usd":            pnl_usd,
            "is_paper":           bool(trade.get("is_paper", False)),
        })
    return positions


@router.get("/history")
async def get_history(limit: int = 50, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ArbitrageTrade)
        .where(ArbitrageTrade.status == ArbitrageStatus.CLOSED)
        .order_by(desc(ArbitrageTrade.closed_at))
        .limit(limit)
    )
    trades = result.scalars().all()
    return [
        {
            "id":            t.id,
            "strategy":      t.strategy,
            "symbol":        t.symbol,
            "exchange_long": t.exchange_long,
            "exchange_short":t.exchange_short,
            "pnl_usd":       t.pnl_usd,
            "pnl_pct":       round((t.pnl_pct or 0) * 100, 3),  # 统一为百分比单位
            "fee_usd":       t.fee_usd,
            "stop_reason":   t.stop_reason,
            "is_paper":      bool(t.is_paper),
            "opened_at":     str(t.opened_at),
            "closed_at":     str(t.closed_at),
        }
        for t in trades
    ]


@router.get("/pnl-history")
async def get_pnl_history(db: AsyncSession = Depends(get_db)):
    """返回逐笔盈亏 + 累计盈亏序列，供折线图使用"""
    result = await db.execute(
        select(ArbitrageTrade)
        .where(ArbitrageTrade.status == ArbitrageStatus.CLOSED)
        .order_by(ArbitrageTrade.closed_at.asc())
    )
    trades = result.scalars().all()
    cumulative = 0.0
    data = []
    for t in trades:
        net = round((t.pnl_usd or 0) - (t.fee_usd or 0), 4)
        cumulative = round(cumulative + net, 4)
        data.append({
            "id":         t.id,
            "label":      t.closed_at.strftime("%m-%d %H:%M") if t.closed_at else "",
            "pnl":        round(t.pnl_usd or 0, 4),
            "fee":        round(t.fee_usd or 0, 4),
            "net":        net,
            "cumulative": cumulative,
            "is_paper":   bool(t.is_paper),
        })
    return data


@router.delete("/history")
async def clear_history(db: AsyncSession = Depends(get_db)):
    """清空所有已平仓记录（活跃仓位不受影响）"""
    result = await db.execute(
        delete(ArbitrageTrade).where(ArbitrageTrade.status == ArbitrageStatus.CLOSED)
    )
    await db.commit()
    return {"cleared": result.rowcount}


@router.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ArbitrageTrade).where(ArbitrageTrade.status == ArbitrageStatus.CLOSED)
    )
    trades = result.scalars().all()
    if not trades:
        return {"total_trades": 0}

    total = len(trades)
    wins = [t for t in trades if (t.pnl_usd or 0) - (t.fee_usd or 0) > 0]
    total_pnl = sum(t.pnl_usd or 0 for t in trades)
    total_fee = sum(t.fee_usd or 0 for t in trades)

    return {
        "total_trades":  total,
        "win_rate":      round(len(wins) / total * 100, 2),
        "total_pnl_usd": round(total_pnl, 4),
        "total_fee_usd": round(total_fee, 4),
        "net_pnl_usd":   round(total_pnl - total_fee, 4),
    }
