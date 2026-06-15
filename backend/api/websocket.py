"""
WebSocket 实时推送：行情、仓位盈亏、系统日志
客户端连接后每秒收到一次快照
"""
import asyncio
import json
import logging
from fastapi import WebSocket, WebSocketDisconnect

from backend.core.market_data import market_data
from backend.core.scanner import scanner
from backend.core.exchange_manager import exchange_manager
from backend.strategies.runner import runner
from backend.core.risk_manager import risk_manager

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self._clients: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self._clients.append(ws)

    def disconnect(self, ws: WebSocket):
        self._clients.remove(ws)

    async def broadcast(self, data: dict):
        payload = json.dumps(data, ensure_ascii=False, default=str)
        dead = []
        for ws in self._clients:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.remove(ws)


ws_manager = ConnectionManager()


async def realtime_snapshot_loop():
    """后台任务：每秒广播一次系统快照"""
    while True:
        try:
            positions = []
            for trade in (t for slot in runner._active_trades.values() for t in slot):
                symbol   = trade["symbol"]
                ex_long  = trade["exchange_long"]
                ex_short = trade["exchange_short"]
                cl = market_data.get_mid(ex_long,  symbol)
                cs = market_data.get_mid(ex_short, symbol)
                entry_long  = trade["entry_price_long"]
                entry_short = trade["entry_price_short"]
                entry_spread_pct = round((entry_short - entry_long) / entry_long * 100, 4) if entry_long else None
                if cl and cs:
                    _, pnl_pct_raw = risk_manager.check_loss(
                        entry_long, entry_short, cl, cs, trade["position_size"]
                    )
                    pnl_pct_val = round(pnl_pct_raw * 100, 3)
                    pnl_long_usd  = (cl - entry_long)  * trade["position_size"]
                    pnl_short_usd = (entry_short - cs) * trade["position_size"]
                    pnl_usd_val   = round(pnl_long_usd + pnl_short_usd, 4)
                    current_spread_pct = round((cs - cl) / cl * 100, 4)
                else:
                    pnl_pct_val = None
                    pnl_usd_val = None
                    current_spread_pct = None
                positions.append({
                    "trade_id":            trade["id"],
                    "symbol":              symbol,
                    "exchange_long":       ex_long,
                    "exchange_short":      ex_short,
                    "pnl_pct":             pnl_pct_val,
                    "pnl_usd":             pnl_usd_val,
                    "position_size":       trade.get("position_size"),
                    "current_price_long":  cl,
                    "current_price_short": cs,
                    "current_spread_pct":  current_spread_pct,
                    "entry_spread_pct":    entry_spread_pct,
                    "is_paper":            bool(trade.get("is_paper", False)),
                })

            opportunities = market_data.compute_opportunities(top_n=9999)
            opp_stats = market_data.get_opportunity_stats()

            snapshot = {
                "type": "snapshot",
                "runner": runner.get_status(),
                "positions": positions,
                "exchanges": exchange_manager.all_exchange_status(),
                "opportunities": opportunities,
                "opp_stats": opp_stats,
            }
            await ws_manager.broadcast(snapshot)
        except Exception as e:
            logger.debug(f"WebSocket broadcast 失败: {e}")
        await asyncio.sleep(1)


async def ws_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()  # 保持连接活跃
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
