from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, delete
from backend.database.db import get_db
from backend.database.models import Order, ArbitrageTrade

router = APIRouter(prefix="/orders", tags=["orders"])


@router.delete("")
async def clear_orders(db: AsyncSession = Depends(get_db)):
    """清空所有订单记录"""
    result = await db.execute(delete(Order))
    await db.commit()
    return {"cleared": result.rowcount}


@router.get("")
async def list_orders(limit: int = 100, trade_id: int = None, db: AsyncSession = Depends(get_db)):
    query = (
        select(Order, ArbitrageTrade.is_paper)
        .outerjoin(ArbitrageTrade, Order.trade_id == ArbitrageTrade.id)
        .order_by(desc(Order.created_at))
        .limit(limit)
    )
    if trade_id:
        query = query.where(Order.trade_id == trade_id)
    result = await db.execute(query)
    rows = result.all()
    return [
        {
            "id": o.id,
            "trade_id": o.trade_id,
            "exchange": o.exchange,
            "symbol": o.symbol,
            "side": o.side,
            "leg": o.leg,
            "order_type": o.order_type,
            "price": o.price,
            "amount": o.amount,
            "filled_amount": o.filled_amount,
            "avg_fill_price": o.avg_fill_price,
            "fee_usd": o.fee_usd,
            "status": o.status,
            "exchange_order_id": o.exchange_order_id,
            "is_paper": bool(is_paper) if is_paper is not None else False,
            "created_at": str(o.created_at),
        }
        for o, is_paper in rows
    ]
