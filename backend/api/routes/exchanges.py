import asyncio
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from backend.core.exchange_manager import exchange_manager
from backend.database.db import get_db
from backend.database.models import SystemSetting

router = APIRouter(prefix="/exchanges", tags=["exchanges"])


async def _persist_exchange_enabled(exchange_id: str, enabled: bool, db: AsyncSession):
    """将交易所启用状态写入数据库，供重启后恢复"""
    key = f"exchange_enabled_{exchange_id}"
    result = await db.execute(select(SystemSetting).where(SystemSetting.key == key))
    record = result.scalar_one_or_none()
    val = "1" if enabled else "0"
    if record:
        record.value = val
    else:
        db.add(SystemSetting(key=key, value=val))
    await db.commit()


class ToggleRequest(BaseModel):
    enabled: bool


class TestnetRequest(BaseModel):
    testnet: bool


@router.get("")
async def list_exchanges():
    """列出所有交易所及其连接状态、测试网状态"""
    return exchange_manager.all_exchange_status()


@router.post("/{exchange_id}/toggle")
async def toggle_exchange(
    exchange_id: str,
    body: ToggleRequest,
    db: AsyncSession = Depends(get_db),
):
    """启用或禁用某个交易所。禁用时自动强制平仓所有涉及该交易所的持仓。"""
    if body.enabled:
        ok = await exchange_manager.enable_exchange(exchange_id)
        if not ok:
            raise HTTPException(status_code=400, detail=f"{exchange_id} 连接失败或不支持")
        await _persist_exchange_enabled(exchange_id, True, db)
        # 模拟盘模式下为新启用的交易所补充虚拟余额
        from backend.config.settings import settings
        from backend.core.paper_balance import paper_balance
        if settings.paper_mode:
            paper_balance.initialize([exchange_id], settings.paper_initial_balance_usd)
        return {"exchange": exchange_id, "enabled": True, "force_closed": 0}
    else:
        # 先找出所有涉及该交易所的活跃仓位
        from backend.strategies.runner import runner
        from backend.core.market_data import market_data
        affected = [
            t["id"]
            for positions in runner._active_trades.values()
            for t in positions
            if t["exchange_long"] == exchange_id or t["exchange_short"] == exchange_id
        ]
        # 并行强制平仓，再断开行情和交易连接
        if affected:
            await asyncio.gather(*[runner.force_close(tid) for tid in affected],
                                 return_exceptions=True)
        await exchange_manager.disable_exchange(exchange_id)
        await market_data.stop_exchange(exchange_id)
        await _persist_exchange_enabled(exchange_id, False, db)

        # 兜底：不管 force_close 是否成功，把内存里仍残留的该交易所持仓全部清除
        for key in list(runner._active_trades.keys()):
            remaining = [
                t for t in runner._active_trades.get(key, [])
                if t["exchange_long"] != exchange_id and t["exchange_short"] != exchange_id
            ]
            if len(remaining) != len(runner._active_trades.get(key, [])):
                if remaining:
                    runner._active_trades[key] = remaining
                else:
                    runner._active_trades.pop(key, None)

        return {"exchange": exchange_id, "enabled": False, "force_closed": len(affected)}


@router.post("/{exchange_id}/testnet")
async def toggle_testnet(exchange_id: str, body: TestnetRequest):
    """
    切换某个交易所的测试网/Demo 模式。
    切换后会自动重新连接。
    - Binance / Bybit：切换到官方 testnet 端点，需填写测试网专用 API Key
    - OKX：切换到 Demo 模拟盘（请求头 x-simulated-trading:1），使用正式账号 Key
    """
    status = exchange_manager.all_exchange_status()
    ex_info = next((s for s in status if s["id"] == exchange_id), None)
    if not ex_info:
        raise HTTPException(status_code=404, detail=f"交易所 {exchange_id} 不存在")
    if body.testnet and not ex_info["testnet_supported"]:
        raise HTTPException(status_code=400, detail=f"{exchange_id} 不支持测试网模式")

    ok = await exchange_manager.set_testnet(exchange_id, body.testnet)
    mode = "测试网" if body.testnet else "正式盘"
    if not ok and ex_info["enabled"]:
        raise HTTPException(status_code=500, detail=f"切换到{mode}后重连失败，请检查 API Key")
    return {
        "exchange": exchange_id,
        "testnet": body.testnet,
        "connected": ok,
    }


@router.get("/{exchange_id}/balance")
async def get_balance(exchange_id: str):
    """查询某个交易所的 USDT 余额。模拟盘模式返回虚拟余额。"""
    from backend.config.settings import settings
    if settings.paper_mode:
        from backend.core.paper_balance import paper_balance
        snap = paper_balance.snapshot().get(exchange_id)
        if snap is None:
            raise HTTPException(status_code=404, detail="该交易所无虚拟余额")
        return {
            "exchange": exchange_id,
            "paper": True,
            "total": snap["total"],
            "free":  snap["available"],
            "used":  snap["reserved"],
        }
    balance = await exchange_manager.fetch_balance(exchange_id)
    if not balance:
        raise HTTPException(status_code=404, detail="交易所未连接或获取余额失败")
    return balance


@router.get("/debug/tickers")
async def debug_tickers():
    """调试接口：查看当前行情缓存状态"""
    from backend.core.market_data import market_data
    tickers = market_data.get_all_tickers()
    summary = {}
    for ex, data in tickers.items():
        valid = {s: {'bid': t.get('bid'), 'ask': t.get('ask')}
                 for s, t in data.items() if t.get('bid') and t.get('ask')}
        summary[ex] = {'total': len(data), 'valid_bid_ask': len(valid),
                        'sample': dict(list(valid.items())[:3])}
    opps = market_data.compute_opportunities(top_n=5)
    return {'tickers': summary, 'top_opportunities': opps}


@router.get("/inspect/{symbol:path}")
async def inspect_symbol(symbol: str):
    """
    合约身份核验：对比各交易所对同一 symbol 的底层合约信息和实时报价。
    用于判断大价差是真实套利机会，还是不同资产恰好使用了相同的 ccxt symbol。
    """
    from backend.core.market_data import market_data

    active = exchange_manager.active_exchanges()
    result: dict = {"symbol": symbol, "exchanges": [], "verdict": {}}

    prices = []
    for name in active:
        ex = exchange_manager.get_market_data_exchange(name)
        if not ex:
            continue

        market = ex.markets.get(symbol, {})
        info = market.get("info", {})

        # 各所内部合约 ID（Binance=HUSDT, OKX=H-USDT-SWAP, Bybit=HUSDT）
        internal_id = market.get("id", "—")
        contract_size = market.get("contractSize")
        base = market.get("base", "—")
        base_id = market.get("baseId", "—")
        settle = market.get("settle", "—")

        # 尽量从原始 info 提取底层标的名（各所字段名不同）
        underlying = (
            info.get("underlyingSymbol")    # Binance
            or info.get("underlying")       # Bybit
            or info.get("uly")              # OKX
            or info.get("baseCurrency")
            or base
        )

        ticker = market_data.get_ticker(name, symbol)
        bid  = ticker.get("bid")  if ticker else None
        ask  = ticker.get("ask")  if ticker else None
        last = ticker.get("last") if ticker else None
        mid  = (bid + ask) / 2    if bid and ask else None

        if mid:
            prices.append({"exchange": name, "mid": mid})

        result["exchanges"].append({
            "exchange":      name,
            "internal_id":   internal_id,
            "base":          base,
            "base_id":       base_id,
            "underlying":    underlying,
            "contract_size": contract_size,
            "settle":        settle,
            "bid":           bid,
            "ask":           ask,
            "last":          last,
        })

    # ── 碰撞风险评估 ──────────────────────────────────────────────────────
    if len(prices) >= 2:
        mids = [p["mid"] for p in prices]
        price_ratio = max(mids) / min(mids)
        highest = max(prices, key=lambda p: p["mid"])
        lowest  = min(prices, key=lambda p: p["mid"])

        if price_ratio > 5:
            risk = "high"
            reason = f"价格相差 {price_ratio:.1f}x，极大概率是同名不同资产（symbol 碰撞）"
        elif price_ratio > 1.5:
            risk = "medium"
            reason = f"价格相差 {price_ratio:.1f}x，可能是合约面值不同或同名不同资产，建议人工核实"
        elif price_ratio > 1.1:
            risk = "low"
            reason = f"价格相差 {(price_ratio - 1) * 100:.1f}%，在正常套利区间"
        else:
            risk = "none"
            reason = "各所价格高度一致，是同一资产，价差真实"

        # internal_id 全部不同 = 更强的碰撞信号（不同品种恰好同名）
        ids = [e["internal_id"] for e in result["exchanges"] if e["internal_id"] != "—"]
        id_mismatch = (len(set(ids)) == len(ids)) and (len(ids) > 1)

        result["verdict"] = {
            "collision_risk":     risk,
            "price_ratio":        round(price_ratio, 4),
            "spread_pct":         round((price_ratio - 1) * 100, 4),
            "highest_exchange":   highest["exchange"],
            "lowest_exchange":    lowest["exchange"],
            "id_mismatch":        id_mismatch,
            "reason":             reason,
            "recommendation": (
                "⛔ 跳过——不同资产，价差不可执行" if risk == "high"
                else "⚠️ 需人工核实底层资产" if risk == "medium"
                else "✅ 可考虑执行，注意流动性"
            ),
        }
    else:
        result["verdict"] = {"collision_risk": "unknown", "reason": "报价数据不足"}

    return result
