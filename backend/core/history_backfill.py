"""
1m 历史 K 线回填服务

从多个交易所下载 1m OHLCV，按 {NAS}/{exchange}/{symbol}_1m.csv 存储。
- 无需 API Key（主网公开接口）
- 增量模式：读 CSV 最后时间戳，只下载更新部分
- 支持 7 个交易所：binance / okx / bybit / gateio / bitget / mexc / htx
- 下载前检查 NAS 可用性，断连时不启动
"""

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

import ccxt.async_support as ccxt

from backend.core.nas_storage import get_nas

logger = logging.getLogger(__name__)

TIMEFRAME    = "1m"
BATCH_LIMIT  = 1000       # 每次 fetch 最多拉取的 K 线数
CONCURRENCY  = 3          # 每个交易所并发 symbol 数
RATE_LIMIT_S = 0.2        # 每次请求后等待（秒）
DEFAULT_DAYS = 365        # 默认往前追溯天数

# 所有支持的交易所及其 ccxt 初始化参数
_EXCHANGE_CONFIGS: dict[str, dict] = {
    "binance": {"options": {"defaultType": "future"}, "enableRateLimit": True},
    "okx":     {"options": {"defaultType": "swap"},   "enableRateLimit": True},
    "bybit":   {"options": {"defaultType": "swap"},   "enableRateLimit": True},
    "gate":    {"options": {"defaultType": "swap"},   "enableRateLimit": True},
    "bitget":  {"options": {"defaultType": "swap"},   "enableRateLimit": True},
    "mexc":    {"options": {"defaultType": "swap"},   "enableRateLimit": True},
    "htx":     {"options": {"defaultType": "swap"},   "enableRateLimit": True},
    "kucoin":  {"options": {"defaultType": "swap"},   "enableRateLimit": True},
}


class HistoryBackfillService:

    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self.status: dict = self._empty_status()

    # ── 状态 ────────────────────────────────────────────────────────────

    def _empty_status(self) -> dict:
        return {
            "state":       "idle",
            "total":       0,
            "completed":   0,
            "skipped":     0,
            "errors":      0,
            "written":     0,
            "started_at":  None,
            "finished_at": None,
            "current":     "",
            "days":        DEFAULT_DAYS,
            "nas_available": False,
        }

    def get_status(self) -> dict:
        s = dict(self.status)
        s["progress_pct"] = (
            round(s["completed"] / s["total"] * 100, 1) if s["total"] > 0 else 0
        )
        return s

    def is_running(self) -> bool:
        return self._running

    # ── 启动 / 停止 ──────────────────────────────────────────────────────

    async def start(
        self,
        symbols: list[str],
        days: int = DEFAULT_DAYS,
        exchanges: Optional[list[str]] = None,
    ):
        if self._running:
            return {"error": "回填任务正在运行中"}

        nas = get_nas()
        if not nas.is_available():
            return {
                "error": (
                    "NAS 历史数据目录不可用。请检查 NAS 是否已挂载，"
                    f"以及 Docker 是否已通过 start.sh 启动（目录：{nas._root}）"
                )
            }

        target_exchanges = [
            ex for ex in (exchanges or list(_EXCHANGE_CONFIGS.keys()))
            if ex in _EXCHANGE_CONFIGS
        ]
        total = len(symbols) * len(target_exchanges)

        self.status = {
            **self._empty_status(),
            "state":        "running",
            "total":        total,
            "started_at":   datetime.now(timezone.utc).isoformat(),
            "days":         days,
            "nas_available": True,
        }
        self._running = True
        self._task = asyncio.create_task(
            self._run(symbols, days, target_exchanges)
        )
        return {
            "started":        True,
            "total_tasks":    total,
            "days":           days,
            "timeframe":      TIMEFRAME,
            "exchanges":      target_exchanges,
            "nas_dir":        str(nas._root),
        }

    def stop(self):
        if self._task:
            self._task.cancel()
        self._running = False
        self.status["state"] = "idle"

    # ── 核心流程 ─────────────────────────────────────────────────────────

    async def _run(self, symbols: list[str], days: int, exchanges: list[str]):
        try:
            since_floor = int(
                (datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000
            )

            for ex_name in exchanges:
                if not self._running:
                    break
                ex = await self._make_exchange(ex_name)
                if ex is None:
                    # 整个交易所初始化失败，标记所有 symbol 为错误
                    self.status["errors"]    += len(symbols)
                    self.status["completed"] += len(symbols)
                    continue
                try:
                    await self._backfill_exchange(ex, ex_name, symbols, since_floor)
                finally:
                    await ex.close()

            self.status["state"]       = "done"
            self.status["finished_at"] = datetime.now(timezone.utc).isoformat()
            logger.info(
                f"[回填] 完成：{self.status['completed']} 成功，"
                f"{self.status['errors']} 失败，"
                f"{self.status['written']} 条 K 线已写入"
            )
        except asyncio.CancelledError:
            self.status["state"] = "idle"
        except Exception as e:
            self.status["state"]   = "error"
            self.status["current"] = str(e)
            logger.error(f"[回填] 异常：{e}")
        finally:
            self._running = False

    async def _backfill_exchange(
        self, ex, ex_name: str, symbols: list[str], since_floor: int
    ):
        sem = asyncio.Semaphore(CONCURRENCY)

        async def fetch_one(symbol: str):
            if not self._running:
                return
            async with sem:
                if not self._running:
                    return
                self.status["current"] = f"{ex_name} · {symbol}"
                try:
                    written = await self._fetch_and_save(ex, ex_name, symbol, since_floor)
                    self.status["written"]   += written
                    self.status["completed"] += 1
                except Exception as e:
                    self.status["errors"] += 1
                    logger.debug(f"  {ex_name}/{symbol} 失败：{e}")
                finally:
                    await asyncio.sleep(RATE_LIMIT_S)

        await asyncio.gather(*[fetch_one(s) for s in symbols])

    async def _fetch_and_save(
        self, ex, ex_name: str, symbol: str, since_floor: int
    ) -> int:
        """
        增量拉取 symbol 的 1m K 线并追加到 NAS CSV。
        返回本次写入条数。
        """
        nas = get_nas()

        # 增量起点：CSV 最后时间戳 + 1m（避免重复），但不早于 since_floor
        last = nas.last_ts(ex_name, symbol)
        cursor = max(last + 60_000, since_floor) if last is not None else since_floor

        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        total_written = 0

        while self._running:
            try:
                candles = await ex.fetch_ohlcv(
                    symbol, TIMEFRAME, since=cursor, limit=BATCH_LIMIT
                )
            except Exception as e:
                logger.debug(f"  fetch_ohlcv {ex_name}/{symbol} @{cursor}: {e}")
                break

            if not candles:
                break

            rows: list[tuple] = []
            for c in candles:
                ts_ms = int(c[0])
                # 跳过尚未完成的最新 K 线（最后 2 分钟）
                if ts_ms > now_ms - 120_000:
                    continue
                close = c[4]
                if not close or close <= 0:
                    continue
                rows.append((
                    ts_ms,
                    round(float(c[1]), 8),   # open
                    round(float(c[2]), 8),   # high
                    round(float(c[3]), 8),   # low
                    round(float(close), 8),  # close
                    round(float(c[5] or 0), 4),  # volume
                ))

            written = nas.append(ex_name, symbol, rows)
            total_written += written

            if len(candles) < BATCH_LIMIT:
                break

            cursor = candles[-1][0] + 60_000
            await asyncio.sleep(RATE_LIMIT_S)

        return total_written

    async def _make_exchange(self, name: str):
        cfg = _EXCHANGE_CONFIGS.get(name)
        if not cfg:
            return None
        try:
            cls = getattr(ccxt, name, None)
            if cls is None:
                logger.warning(f"[回填] ccxt 不支持交易所：{name}")
                return None
            ex = cls({**cfg})
            await ex.load_markets()
            logger.info(f"[回填] {name} 就绪（{len(ex.markets)} 个市场）")
            return ex
        except Exception as e:
            logger.warning(f"[回填] {name} 初始化失败：{e}")
            return None


history_backfill = HistoryBackfillService()
