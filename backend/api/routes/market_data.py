from fastapi import APIRouter
from backend.core.market_data import market_data

router = APIRouter(prefix="/market-data", tags=["market-data"])


@router.get("/feed-health")
async def get_feed_health():
    """返回每个交易所行情馈送的新鲜度统计"""
    return market_data.get_feed_health()
