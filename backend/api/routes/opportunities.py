from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from typing import Optional
from backend.core.spread_stats import spread_stats
from backend.core.market_data import market_data
from backend.core.history_backfill import history_backfill

router = APIRouter(prefix="/opportunities", tags=["opportunities"])


@router.get("/spread-stats")
async def get_spread_stats(
    symbol:     str = Query(..., description="合约 symbol，如 BTC/USDT:USDT"),
    exchange_a: str = Query(..., description="交易所 A"),
    exchange_b: str = Query(..., description="交易所 B"),
    days:       int = Query(7,   ge=1, le=90, description="实时快照统计窗口天数（历史K线固定90天）"),
):
    """
    返回两所之间某个 symbol 的历史价差统计（μ/σ/百分位/动态阈值）
    以及过去 N 天的完整历史时间序列，供前端绘图和展示 z-score。
    """
    stats = await spread_stats.get_spread_stats(symbol, exchange_a, exchange_b, days)

    # 附加当前实时价差与 z-score（如果统计充分）
    if stats.get("sufficient") and stats.get("std", 0) > 0:
        opps = market_data.compute_opportunities(top_n=500)
        for o in opps:
            if (o["symbol"] == symbol
                    and {o["buy_exchange"], o["sell_exchange"]} == {exchange_a, exchange_b}):
                stats["current_spread"] = o["spread_pct"]
                stats["z_score"] = spread_stats.compute_zscore(
                    o["spread_pct"], stats["mean"], stats["std"]
                )
                break

    # 附加当前自定义阈值（如果有）
    ex_first, ex_second = sorted([exchange_a, exchange_b])
    custom_list = spread_stats.list_custom_thresholds()
    custom = next((c for c in custom_list
                   if c["symbol"] == symbol
                   and c["exchange_a"] == ex_first
                   and c["exchange_b"] == ex_second), None)
    stats["custom_threshold"] = custom

    return stats


# ── 自定义阈值 API ────────────────────────────────────────────────────────

class CustomThresholdRequest(BaseModel):
    symbol:     str
    exchange_a: str
    exchange_b: str
    open_thr:   float  # 百分比单位，如 0.30 表示 0.30%
    close_thr:  float


@router.post("/custom-threshold")
async def set_custom_threshold(req: CustomThresholdRequest):
    """设置某品种+交易所对的自定义开平仓阈值，覆盖统计阈值"""
    if req.open_thr <= 0 or req.close_thr < 0:
        raise HTTPException(status_code=400, detail="阈值须为正数")
    spread_stats.set_custom_threshold(
        req.symbol, req.exchange_a, req.exchange_b,
        req.open_thr, req.close_thr,
    )
    return {"saved": True, "symbol": req.symbol,
            "exchange_a": req.exchange_a, "exchange_b": req.exchange_b,
            "open_thr": req.open_thr, "close_thr": req.close_thr}


@router.delete("/custom-threshold")
async def delete_custom_threshold(
    symbol:     str = Query(...),
    exchange_a: str = Query(...),
    exchange_b: str = Query(...),
):
    """清除某品种+交易所对的自定义阈值，恢复统计阈值"""
    removed = spread_stats.clear_custom_threshold(symbol, exchange_a, exchange_b)
    return {"cleared": removed}


@router.get("/custom-thresholds")
async def list_custom_thresholds():
    """列出所有自定义阈值"""
    return spread_stats.list_custom_thresholds()


# ── 历史回填 API ──────────────────────────────────────────────────────────

class BackfillRequest(BaseModel):
    days: int = 365  # 默认回追 1 年（各所实际可用历史以 API 返回为准）
    exchanges: Optional[list[str]] = None  # None = 全部 7 个交易所


@router.post("/backfill/start")
async def start_backfill(req: BackfillRequest):
    """启动 1m K 线历史数据回填任务（下载至 NAS CSV，后台异步运行）"""
    if history_backfill.is_running():
        raise HTTPException(status_code=409, detail="回填任务已在运行中")

    all_tickers = market_data.get_all_tickers()
    symbols = list({s for tickers in all_tickers.values() for s in tickers})
    if not symbols:
        raise HTTPException(status_code=400, detail="没有可用的行情数据，请先连接交易所并等待价格加载")

    result = await history_backfill.start(symbols, days=req.days, exchanges=req.exchanges)
    if "error" in result:
        raise HTTPException(status_code=503, detail=result["error"])
    return result


@router.get("/backfill/nas-status")
async def nas_status():
    """查询历史数据存储状态：是否挂载 NAS / 使用本地回退目录，及各交易所已下载 symbol 数"""
    from backend.core.nas_storage import get_nas
    nas = get_nas()
    kind = nas.storage_kind()           # 'nas' | 'local' | 'unavailable'
    nas_mounted = nas.is_nas_mounted()
    info: dict = {
        "available":    nas.is_available(),   # 存储是否可读（NAS 或本地均算）
        "nas_mounted":  nas_mounted,          # 是否真正挂载了 NAS
        "storage_kind": kind,
        "has_data":     nas.has_data(),
        "path":         str(nas._root),
        "exchanges":    {},
    }
    if nas.is_available():
        for ex in nas.list_exchanges():
            ex_dir = nas._root / ex
            try:
                count = sum(1 for f in ex_dir.glob("*_1m.csv"))
            except OSError:
                count = 0
            info["exchanges"][ex] = {"symbol_count": count}
    return info


@router.post("/backfill/stop")
async def stop_backfill():
    """中止正在运行的回填任务"""
    if not history_backfill.is_running():
        raise HTTPException(status_code=400, detail="当前没有运行中的回填任务")
    history_backfill.stop()
    return {"stopped": True}


@router.get("/backfill/status")
async def backfill_status():
    """查询回填任务进度"""
    return history_backfill.get_status()
