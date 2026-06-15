import asyncio
import logging
from collections import deque
from typing import Optional
from datetime import datetime, timezone
from backend.core.exchange_manager import exchange_manager
from backend.config.settings import settings

logger = logging.getLogger(__name__)

# 手续费：开仓 + 平仓各两腿（taker × 4）
TAKER_FEE_PCT = 0.05        # 0.05% per leg
SLIPPAGE_PCT  = 0.03        # 0.03% per leg（模拟盘 market order 冲击成本）
# 真实交易往返手续费（不含滑点，用于扫描阈值计算）
ROUND_TRIP_FEE_PCT = TAKER_FEE_PCT * 4          # 0.20%
# 模拟盘往返总成本（含滑点，paper executor 内部使用）
PAPER_ROUND_TRIP_COST_PCT = (TAKER_FEE_PCT + SLIPPAGE_PCT) * 4  # 0.32%

# 支持 watch_tickers WebSocket 的交易所（ccxt.pro 4.5.x 实测）
# HTX 不支持 watchTickers，回退到 REST 轮询
_WS_CAPABLE = {"binance", "okx", "bybit", "gate", "bitget"}
# watch_tickers 不含 bid/ask，需额外运行 watch_bids_asks 补充
_WS_USE_BIDS_ASKS = {"binance", "gate"}


TICKER_STALE_SECS = 30   # 超过此秒数未更新的行情视为过期，返回 None


class MarketDataService:
    """
    行情数据服务：WebSocket 实时推送（< 50ms），HTX 回退 REST 轮询。
    额外提供实时跨交易所价差机会计算，支持 WebSocket 推送。
    """

    def __init__(self):
        self._tickers: dict[str, dict[str, dict]] = {}
        self._ticker_ts: dict[str, dict[str, float]] = {}  # exchange -> symbol -> update_time
        self._spread_history: dict[str, deque] = {}
        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._exchange_tasks: dict[str, list[asyncio.Task]] = {}  # exchange -> tasks
        self._watched_symbols: set[str] = set()
        self._ws_exchanges: dict = {}
        self._markets_cache: dict[str, dict] = {}  # exchange -> markets，避免 WS 重连时重复 load_markets

    def _apply_tickers(self, exchange: str, valid: dict):
        """统一写入 ticker 数据并记录时间戳"""
        now = datetime.now(timezone.utc).timestamp()
        self._tickers.setdefault(exchange, {}).update(valid)
        ts = self._ticker_ts.setdefault(exchange, {})
        for sym in valid:
            ts[sym] = now

    def _apply_bids_asks(self, exchange: str, valid: dict):
        """合并 bid/ask 到现有 ticker（保留 last/volume 等字段）并更新时间戳"""
        now = datetime.now(timezone.utc).timestamp()
        exch_tickers = self._tickers.setdefault(exchange, {})
        ts = self._ticker_ts.setdefault(exchange, {})
        for sym, ba in valid.items():
            existing = exch_tickers.get(sym, {})
            exch_tickers[sym] = {**existing, "bid": ba["bid"], "ask": ba["ask"]}
            ts[sym] = now

    async def start(self, symbols: list[str], interval: Optional[float] = None):
        """启动行情服务：WS 能力交易所走 WebSocket，其余走 REST 轮询"""
        if interval is None:
            interval = settings.rest_poll_interval
        self._running = True
        self._watched_symbols = set(symbols)
        active = exchange_manager.active_exchanges()

        for ex_name in active:
            self._start_exchange_tasks(ex_name, interval)

        logger.info(
            f"行情服务已启动，监控 {len(symbols)} 个交易对，"
            f"WS: {[e for e in active if e in _WS_CAPABLE]}，"
            f"REST: {[e for e in active if e not in _WS_CAPABLE]}"
        )

    def _start_exchange_tasks(self, ex_name: str, interval: Optional[float] = None):
        """为单个交易所启动行情任务（WS 或 REST），记录 task 引用"""
        if interval is None:
            interval = settings.rest_poll_interval
        ex_tasks = []
        if ex_name in _WS_CAPABLE:
            t = asyncio.create_task(self._watch_tickers_ws(ex_name))
            ex_tasks.append(t)
            if ex_name in _WS_USE_BIDS_ASKS:
                t_ba = asyncio.create_task(self._watch_bids_asks_ws(ex_name))
                ex_tasks.append(t_ba)
        else:
            t = asyncio.create_task(self._poll_tickers(ex_name, interval))
            ex_tasks.append(t)
        self._tasks.extend(ex_tasks)
        self._exchange_tasks[ex_name] = ex_tasks

    async def stop_exchange(self, exchange: str):
        """停止某个交易所的行情任务并清除其价格缓存"""
        for t in self._exchange_tasks.pop(exchange, []):
            t.cancel()
        ws_ex = self._ws_exchanges.pop(exchange, None)
        if ws_ex:
            try:
                await ws_ex.close()
            except Exception:
                pass
        self._tickers.pop(exchange, None)
        self._ticker_ts.pop(exchange, None)
        logger.info(f"[行情] {exchange} 行情任务已停止，价格缓存已清除")

    def update_symbols(self, symbols: list[str]):
        """动态更新监控品种列表，下一次迭代即生效"""
        new_set = set(symbols)
        added = new_set - self._watched_symbols
        removed = self._watched_symbols - new_set
        if added or removed:
            self._watched_symbols = new_set
            logger.info(f"[行情] 监控品种更新：+{len(added)} 新增，-{len(removed)} 移除，共 {len(new_set)} 个")

    async def stop(self):
        self._running = False
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()
        for ws_ex in list(self._ws_exchanges.values()):
            try:
                await ws_ex.close()
            except Exception:
                pass
        self._ws_exchanges.clear()

    async def _make_ws_exchange(self, exchange: str):
        """创建 ccxt.pro WebSocket 公开行情实例（无 API Key）"""
        try:
            import ccxt.pro as ccxtpro
        except ImportError:
            logger.error("ccxt.pro 未安装，无法使用 WebSocket")
            return None

        cls = getattr(ccxtpro, exchange, None)
        if cls is None:
            logger.warning(f"[WS] ccxt.pro 不支持交易所: {exchange}")
            return None

        if exchange == "binance":
            opts = {"options": {"defaultType": "future"}, "enableRateLimit": True}
        else:
            opts = {"options": {"defaultType": "swap"}, "enableRateLimit": True}

        ex = cls(opts)
        # 重连时复用已缓存的市场结构，避免每次重连都重新下载整份 markets（大体积 REST 调用）
        cached = self._markets_cache.get(exchange)
        if cached:
            ex.markets = cached
            ex.markets_by_id = ex.index_by(list(cached.values()), "id") if cached else {}
            ex.symbols = sorted(cached.keys())
            logger.debug(f"[WS] {exchange} 复用缓存市场结构 ({len(cached)} 个)，跳过 load_markets")
            return ex
        try:
            await ex.load_markets()
            self._markets_cache[exchange] = ex.markets
            logger.info(f"[WS] {exchange} 市场加载完成 ({len(ex.markets)} 个)")
        except Exception as e:
            logger.warning(f"[WS] {exchange} load_markets 失败: {e}，继续尝试订阅")
        return ex

    async def _watch_tickers_ws(self, exchange: str):
        """
        WebSocket 订阅实时 ticker 推送。
        断线后指数退避重连，最长 30 秒；连续失败 3 次则永久降级到 REST 轮询。
        """
        backoff = 1.0
        fail_count = 0
        while self._running:
            ws_ex = None
            try:
                ws_ex = await self._make_ws_exchange(exchange)
                if ws_ex is None:
                    logger.warning(f"[WS] {exchange} 无法创建 WS 实例，降级到 REST 轮询")
                    await self._poll_tickers(exchange, settings.rest_poll_interval)
                    return

                self._ws_exchanges[exchange] = ws_ex
                connected = False

                while self._running:
                    ex_markets = ws_ex.markets or {}
                    symbols_list = [s for s in self._watched_symbols if s in ex_markets]
                    if not symbols_list:
                        await asyncio.sleep(1)
                        continue

                    tickers = await ws_ex.watch_tickers(symbols_list)
                    valid = {
                        sym: t for sym, t in tickers.items()
                        if t.get("bid") and t.get("ask")
                    }
                    if valid:
                        if not connected:
                            logger.info(f"[WS] {exchange} WebSocket 连接已建立，开始接收数据")
                            connected = True
                            backoff = 1.0
                            fail_count = 0
                        self._apply_tickers(exchange, valid)

            except asyncio.CancelledError:
                raise
            except Exception as e:
                fail_count += 1
                logger.warning(f"[WS] {exchange} 断线 (#{fail_count}): {str(e)[:120]}，{backoff:.0f}s 后重连")
                old = self._ws_exchanges.pop(exchange, None)
                if old:
                    try:
                        await old.close()
                    except Exception:
                        pass
                if fail_count >= 3:
                    logger.warning(f"[WS] {exchange} 连续失败 {fail_count} 次，永久降级到 REST 轮询")
                    await self._poll_tickers(exchange, settings.rest_poll_interval)
                    return
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    async def _watch_bids_asks_ws(self, exchange: str):
        """
        watch_bids_asks 补充流：专为 watch_tickers 不含 bid/ask 的交易所提供实时买卖价。
        与 _watch_tickers_ws 并行运行，数据写入同一 _tickers dict。
        """
        backoff = 1.0
        fail_count = 0
        while self._running:
            ws_ex = None
            try:
                ws_ex = await self._make_ws_exchange(exchange)
                if ws_ex is None or not ws_ex.has.get("watchBidsAsks"):
                    return

                # 不存储到 _ws_exchanges（已由 _watch_tickers_ws 管理）
                connected = False
                while self._running:
                    ex_markets = ws_ex.markets or {}
                    symbols_list = [s for s in self._watched_symbols if s in ex_markets]
                    if not symbols_list:
                        await asyncio.sleep(1)
                        continue

                    bids_asks = await ws_ex.watch_bids_asks(symbols_list)
                    valid = {
                        sym: ba for sym, ba in bids_asks.items()
                        if ba.get("bid") and ba.get("ask")
                    }
                    if valid:
                        if not connected:
                            logger.info(f"[WS-BA] {exchange} bid/ask 流已建立，开始接收数据")
                            connected = True
                            backoff = 1.0
                            fail_count = 0
                        self._apply_bids_asks(exchange, valid)

            except asyncio.CancelledError:
                raise
            except Exception as e:
                fail_count += 1
                logger.warning(f"[WS-BA] {exchange} 断线 (#{fail_count}): {str(e)[:100]}，{backoff:.0f}s 后重连")
                if ws_ex:
                    try:
                        await ws_ex.close()
                    except Exception:
                        pass
                if fail_count >= 3:
                    logger.warning(f"[WS-BA] {exchange} 连续失败 {fail_count} 次，放弃 bid/ask 流（REST 轮询已覆盖）")
                    return
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    async def _poll_tickers(self, exchange: str, interval: float):
        while self._running:
            ex = exchange_manager.get_market_data_exchange(exchange)
            if ex:
                symbols_set = self._watched_symbols
                try:
                    tickers = await ex.fetch_tickers()
                    valid = {
                        sym: t for sym, t in tickers.items()
                        if sym in symbols_set and t.get("bid") and t.get("ask")
                    }

                    if not valid and ex.has.get("fetchBidsAsks"):
                        logger.debug(f"{exchange} fetch_tickers 无 bid/ask，尝试 fetch_bids_asks")
                        ba = await ex.fetch_bids_asks()
                        for sym, t in ba.items():
                            if sym in symbols_set and t.get("bid") and t.get("ask"):
                                existing = tickers.get(sym, {})
                                valid[sym] = {**existing, "bid": t["bid"], "ask": t["ask"]}

                    # fetch_tickers returned data but no bid/ask — fetch individually in parallel
                    if not valid and tickers:
                        ex_markets = getattr(ex, "markets", {}) or {}
                        target = [s for s in symbols_set if s in ex_markets]
                        sem = asyncio.Semaphore(20)

                        async def _fetch_one(sym: str):
                            async with sem:
                                try:
                                    t = await ex.fetch_ticker(sym)
                                    if t.get("bid") and t.get("ask"):
                                        return sym, t
                                except Exception:
                                    pass
                            return None

                        results = await asyncio.gather(*[_fetch_one(s) for s in target])
                        batch = {sym: t for r in results if r for sym, t in [r]}
                        if batch:
                            logger.debug(f"{exchange} 逐单拉取 bid/ask 成功: {len(batch)}/{len(target)} 个")
                            valid = batch

                    if valid:
                        self._apply_tickers(exchange, valid)
                except Exception as e:
                    logger.debug(f"{exchange} 全量 ticker 拉取失败，转单个: {str(e)[:100]}")
                    for sym in list(symbols_set):
                        try:
                            t = await ex.fetch_ticker(sym)
                            if t.get("bid") and t.get("ask"):
                                self._tickers.setdefault(exchange, {})[sym] = t
                        except Exception:
                            pass
            await asyncio.sleep(interval)

    def _is_fresh(self, exchange: str, symbol: str) -> bool:
        ts = self._ticker_ts.get(exchange, {}).get(symbol, 0)
        return (datetime.now(timezone.utc).timestamp() - ts) <= TICKER_STALE_SECS

    def get_ticker(self, exchange: str, symbol: str) -> Optional[dict]:
        if not self._is_fresh(exchange, symbol):
            return None
        return self._tickers.get(exchange, {}).get(symbol)

    def get_bid(self, exchange: str, symbol: str) -> Optional[float]:
        t = self.get_ticker(exchange, symbol)
        return t.get("bid") if t else None

    def get_ask(self, exchange: str, symbol: str) -> Optional[float]:
        t = self.get_ticker(exchange, symbol)
        return t.get("ask") if t else None

    def get_mid(self, exchange: str, symbol: str) -> Optional[float]:
        bid = self.get_bid(exchange, symbol)
        ask = self.get_ask(exchange, symbol)
        if bid and ask:
            return (bid + ask) / 2
        return None

    def get_all_tickers(self) -> dict:
        return self._tickers

    def get_feed_health(self) -> dict:
        """
        返回每个交易所的行情健康状态。
        {exchange: {"fresh": int, "stale": int, "last_update_secs": float, "healthy": bool}}
        """
        now = datetime.now(timezone.utc).timestamp()
        result = {}
        for exchange, sym_map in self._tickers.items():
            ts_map = self._ticker_ts.get(exchange, {})
            fresh = stale = 0
            latest_ts = 0.0
            for sym in sym_map:
                ts = ts_map.get(sym, 0)
                if ts > latest_ts:
                    latest_ts = ts
                if (now - ts) <= TICKER_STALE_SECS:
                    fresh += 1
                else:
                    stale += 1
            last_secs = round(now - latest_ts, 1) if latest_ts else None
            result[exchange] = {
                "fresh":           fresh,
                "stale":           stale,
                "total":           fresh + stale,
                "last_update_secs": last_secs,
                "healthy":         fresh > 0 and (last_secs is not None and last_secs <= TICKER_STALE_SECS),
            }
        return result

    def compute_opportunities(self, top_n: int = 40) -> list[dict]:
        """
        扫描所有已监控合约，计算实时跨交易所价差套利机会。
        返回按 spread_pct 降序的列表（最多 top_n 条）。
        """
        exchanges = list(self._tickers.keys())
        if len(exchanges) < 2:
            return []

        all_symbols: set[str] = set()
        for ex_tickers in self._tickers.values():
            all_symbols.update(ex_tickers.keys())

        results = []
        now_iso = datetime.now(timezone.utc).isoformat()

        for symbol in all_symbols:
            prices = []
            for ex in exchanges:
                ticker = self._tickers.get(ex, {}).get(symbol)
                if not ticker:
                    continue
                bid = ticker.get("bid")
                ask = ticker.get("ask")
                if bid and ask and float(ask) > 0 and float(bid) > 0:
                    prices.append({
                        "exchange": ex,
                        "bid": float(bid),
                        "ask": float(ask),
                        "last": float(ticker.get("last") or bid),
                        "volume": float(ticker.get("quoteVolume") or 0),
                    })

            if len(prices) < 2:
                continue

            best_buy = min(prices, key=lambda x: x["ask"])
            best_sell = max(prices, key=lambda x: x["bid"])

            if best_buy["exchange"] == best_sell["exchange"]:
                continue

            spread = best_sell["bid"] - best_buy["ask"]
            spread_pct = spread / min(best_sell["bid"], best_buy["ask"]) * 100
            price_collision = best_sell["bid"] / best_buy["ask"] > 2

            hist_key = f"{symbol}|{best_buy['exchange']}|{best_sell['exchange']}"
            if hist_key not in self._spread_history:
                self._spread_history[hist_key] = deque(maxlen=120)
            self._spread_history[hist_key].append({
                "ts": now_iso,
                "pct": round(spread_pct, 5),
            })

            all_prices = {
                p["exchange"]: {
                    "bid": round(p["bid"], 6),
                    "ask": round(p["ask"], 6),
                    "last": round(p["last"], 6),
                }
                for p in prices
            }

            history = list(self._spread_history.get(hist_key, []))[-30:]

            net_profit_pct = spread_pct - ROUND_TRIP_FEE_PCT

            results.append({
                "symbol": symbol,
                "spread_pct": round(spread_pct, 5),
                "net_profit_pct": round(net_profit_pct, 5),
                "effective_cost_pct": round(ROUND_TRIP_FEE_PCT, 5),
                "spread_usd": round(spread, 8),
                "buy_exchange": best_buy["exchange"],
                "sell_exchange": best_sell["exchange"],
                "buy_price": round(best_buy["ask"], 8),
                "sell_price": round(best_sell["bid"], 8),
                "all_prices": all_prices,
                "volume_24h": round(best_buy["volume"]),
                "history": history,
                "profitable": net_profit_pct > 0,
                "price_collision": price_collision,
            })

        results.sort(key=lambda x: x["spread_pct"], reverse=True)
        return results[:top_n]

    def get_opportunity_stats(self) -> dict:
        """返回机会统计摘要，用于 Dashboard 头部展示"""
        opps = self.compute_opportunities(top_n=100)
        if not opps:
            return {"total": 0, "profitable": 0, "max_spread": 0.0, "avg_spread": 0.0}
        profitable = [o for o in opps if o["profitable"]]
        spreads = [o["spread_pct"] for o in opps]
        return {
            "total": len(opps),
            "profitable": len(profitable),
            "max_spread": round(max(spreads), 4),
            "avg_spread": round(sum(spreads) / len(spreads), 4),
        }


market_data = MarketDataService()
