"""
价差统计服务

两个独立数据源，分别统计，互不混用：

  realtime  → price_snapshots 表
              来源：后台每 15 分钟采集的实时 bid/ask 快照
              优势：真实买卖价，反映实际可成交价差
              劣势：启动初期数据少（需积累 6h+ 才达 MIN_SAMPLES）

  historical → ohlcv_history 表
              来源：history_backfill 从交易所 API 下载的历史 1h K 线
              优势：一次性覆盖数月历史，阈值统计立即可用
              劣势：收盘价，不含 bid/ask spread，精度略低

阈值优先级：realtime 数据达到 MIN_SAMPLES → 用 realtime；
           否则 → 用 historical（如果有）；
           两者都不足 → 返回 None，策略 fallback 到固定阈值。
"""

import asyncio
import logging
import math
from datetime import datetime, timezone, timedelta
from typing import Optional

from sqlalchemy import select, delete
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from backend.database.db import AsyncSessionLocal
from backend.database.models import PriceSnapshot, OhlcvHistory

logger = logging.getLogger(__name__)

SNAPSHOT_INTERVAL = 15        # 15 秒采集一次（更快积累样本）
RETENTION_DAYS    = 2         # 保留 2 天
MIN_SAMPLES       = 120       # 至少 120 个对齐点（约 30 分钟）才启用动态阈值
OPEN_Z            = 1.5   # 开仓：μ + 1.5σ（原 2.0，降低后触发更频繁）
CLOSE_Z           = 0.5
HIST_CACHE_TTL    = 3600      # NAS 历史统计缓存有效期（秒）


class SpreadStatsService:

    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        # key: (symbol, ex_first_alpha, ex_second_alpha)
        # value 包含 source 字段：'realtime' | 'historical'
        self._cache: dict = {}
        # NAS 历史统计缓存（on-demand，TTL=1h）
        # key: (symbol, ex_first_alpha, ex_second_alpha) → (result_dict, computed_at)
        self._hist_cache: dict = {}
        # 手动覆盖阈值，优先于统计阈值
        # key: (symbol, ex_first_alpha, ex_second_alpha) → {open, close}
        self._custom: dict = {}

    # ── 生命周期 ──────────────────────────────────────────────────────

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("价差统计服务已启动（1 分钟快照间隔，保留 2 天）")

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()

    # ── 后台循环 ──────────────────────────────────────────────────────

    async def _loop(self):
        while self._running:
            await asyncio.sleep(SNAPSHOT_INTERVAL)
            try:
                await self._write_snapshots()
                await self._cleanup_old()
                await self._refresh_cache()
            except Exception as e:
                logger.warning(f"价差快照写入失败: {e}")

    async def _write_snapshots(self):
        """每 1 分钟采集一次实时价格，写入 price_snapshots（实时数据源）"""
        from backend.core.market_data import market_data

        all_tickers = market_data.get_all_tickers()
        if not all_tickers:
            return

        now = datetime.now(timezone.utc)
        bucket_ts = now.replace(second=0, microsecond=0)

        rows = []
        for exchange, tickers in all_tickers.items():
            for symbol, t in tickers.items():
                bid = t.get("bid")
                ask = t.get("ask")
                if not bid or not ask:
                    continue
                mid = (float(bid) + float(ask)) / 2
                rows.append(PriceSnapshot(
                    exchange=exchange,
                    symbol=symbol,
                    bid=float(bid),
                    ask=float(ask),
                    mid=round(mid, 8),
                    recorded_at=bucket_ts,
                ))

        if not rows:
            return

        row_dicts = [
            {"exchange": r.exchange, "symbol": r.symbol,
             "bid": r.bid, "ask": r.ask, "mid": r.mid, "recorded_at": r.recorded_at}
            for r in rows
        ]
        async with AsyncSessionLocal() as db:
            # on_conflict_do_nothing：重启或延迟写入同一分钟时跳过重复行而不抛 IntegrityError
            await db.execute(
                sqlite_insert(PriceSnapshot).values(row_dicts).on_conflict_do_nothing()
            )
            await db.commit()
        logger.debug(f"实时快照写入 {len(rows)} 条（{len(all_tickers)} 所）")

    async def _cleanup_old(self):
        cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(PriceSnapshot).where(PriceSnapshot.recorded_at < cutoff)
            )
            await db.commit()

    # ── 缓存刷新 ──────────────────────────────────────────────────────

    async def _refresh_cache(self):
        """
        刷新所有活跃交易对的阈值缓存。

        关键优化（应对 8 所 × 28 对组合爆炸）：
        - 每个 symbol 只读一次各交易所 CSV，然后在内存中计算全部 C(n,2) 对
        - NAS 读取次数从 O(pairs×2) 降至 O(exchanges)，约减少 7 倍
        - 4 分钟预算不够时随机排序保证长期公平覆盖
        """
        import random
        from backend.core.market_data import market_data
        from backend.core.exchange_manager import exchange_manager
        from backend.core.nas_storage import get_nas
        from itertools import combinations
        from datetime import timedelta

        active = exchange_manager.active_exchanges()
        if len(active) < 2:
            return

        all_symbols: set = set()
        for tickers in market_data.get_all_tickers().values():
            all_symbols.update(tickers.keys())

        symbol_list = list(all_symbols)
        random.shuffle(symbol_list)

        nas = get_nas()
        nas_ok = nas.is_available()
        since_ms = int(
            (datetime.now(timezone.utc) - timedelta(days=90)).timestamp() * 1000
        )

        refreshed = 0
        loop = asyncio.get_event_loop()
        deadline = loop.time() + 240  # 4 分钟预算

        for symbol in symbol_list:
            if loop.time() > deadline:
                logger.debug("刷新缓存超时（4min），剩余 symbol 延至下轮")
                break

            # ── 每个 symbol 只读一次各所数据 ──────────────────────────
            rt_maps: dict[str, dict] = {}    # exchange → {ts: mid}（实时快照）
            nas_maps: dict[str, dict] = {}   # exchange → {datetime: close}（NAS CSV）

            # 实时快照：一次性从 DB 拿全部交易所该 symbol 的数据
            cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
            async with AsyncSessionLocal() as db:
                res = await db.execute(
                    select(
                        PriceSnapshot.exchange,
                        PriceSnapshot.recorded_at,
                        PriceSnapshot.mid,
                    )
                    .where(
                        PriceSnapshot.symbol == symbol,
                        PriceSnapshot.recorded_at >= cutoff,
                        PriceSnapshot.mid.isnot(None),
                    )
                    .order_by(PriceSnapshot.recorded_at)
                )
                for row in res.all():
                    rt_maps.setdefault(row.exchange, {})[row.recorded_at] = row.mid

            # NAS CSV：每所读一次
            if nas_ok:
                for ex in active:
                    m = nas.read_as_map(ex, symbol, since_ms=since_ms, step=60)
                    if m:
                        nas_maps[ex] = m

            # ── 计算所有交易所对 ────────────────────────────────────────
            for ex_a, ex_b in combinations(active, 2):
                ex_first, ex_second = sorted([ex_a, ex_b])

                # 优先用实时快照
                if ex_first in rt_maps and ex_second in rt_maps:
                    stats = _compute_stats(
                        rt_maps[ex_first], rt_maps[ex_second],
                        symbol, ex_first, ex_second,
                        source="realtime", bucket_label="1m 实时快照",
                    )
                    if stats.get("sufficient"):
                        self._cache[(symbol, ex_first, ex_second)] = stats
                        refreshed += 1
                        continue

                # fallback：NAS 历史
                if ex_first in nas_maps and ex_second in nas_maps:
                    stats = _compute_stats(
                        nas_maps[ex_first], nas_maps[ex_second],
                        symbol, ex_first, ex_second,
                        source="historical", bucket_label="1m NAS K线",
                    )
                    stats.pop("history", None)
                    if stats.get("sufficient"):
                        self._cache[(symbol, ex_first, ex_second)] = stats
                        refreshed += 1

        n_pairs = len(active) * (len(active) - 1) // 2
        logger.info(
            f"动态阈值缓存已刷新：{refreshed} 个币对有充足数据"
            f"（{len(active)} 所 × C(n,2)={n_pairs} 对）"
        )

    async def _best_stats(self, symbol: str, ex_a: str, ex_b: str) -> Optional[dict]:
        """
        优先返回实时统计；若实时样本不足，fallback 到历史统计。
        后台调用使用 return_history=False 以减少 NAS 读取量（step=60，不含 history 数组）。
        """
        rt = await self.get_spread_stats_realtime(symbol, ex_a, ex_b)
        if rt.get("sufficient"):
            return rt

        hist = await self.get_spread_stats_historical(
            symbol, ex_a, ex_b, return_history=False
        )
        if hist.get("sufficient"):
            return hist

        return rt  # 返回实时结果（包含积累进度信息），即使 sufficient=False

    # ── 供策略同步调用 ────────────────────────────────────────────────

    def get_thresholds(self, symbol: str, ex_long: str, ex_short: str):
        """
        同步读缓存阈值，返回 (open_threshold, close_threshold, source) 或 None。

        有向价差定义：spread = (price_second_alpha - price_first_alpha) / price_first_alpha × 100
        - ex_long == ex_first（字母序靠前）→ 正方向：spread > μ + open_z·σ 时开仓
        - ex_long == ex_second（字母序靠后）→ 负方向：spread < μ - open_z·σ 时开仓
          两者统一返回正值阈值（调用方与 spread_pct > 0 比较）。

        自定义覆盖阈值（通过 API 设置）优先于统计阈值。
        """
        from backend.core.market_data import ROUND_TRIP_FEE_PCT

        ex_first, ex_second = sorted([ex_long, ex_short])

        # 优先使用手动覆盖阈值
        custom = self._custom.get((symbol, ex_first, ex_second))
        if custom:
            return custom["open"], custom["close"], "manual"

        # 实时统计（后台每 15 分钟更新）
        entry = self._cache.get((symbol, ex_first, ex_second))
        if not entry or not entry.get("sufficient"):
            # NAS 历史统计（API 调用时按需填充，1h TTL）
            cached_hist = self._hist_cache.get((symbol, ex_first, ex_second))
            if cached_hist:
                hist_result, hist_ts = cached_hist
                age = (datetime.now(timezone.utc) - hist_ts).total_seconds()
                if age < HIST_CACHE_TTL and hist_result.get("sufficient"):
                    entry = hist_result
                    # 使用 historical 数据计算方向感知阈值
                    mean = entry["mean"]
                    std  = entry["std"]
                    from backend.config.settings import settings as _settings
                    _floor = _settings.min_spread_pct * 100
                    if ex_long == ex_first:
                        open_thr  = max(mean + OPEN_Z  * std, _floor)
                        close_thr = max(mean + CLOSE_Z * std, 0.0)
                    else:
                        open_thr  = max(-(mean - OPEN_Z  * std), _floor)
                        close_thr = max(-(mean - CLOSE_Z * std), 0.0)
                    return open_thr, close_thr, "historical_nas"
            return None

        mean = entry["mean"]
        std  = entry["std"]

        from backend.config.settings import settings as _settings
        _floor = _settings.min_spread_pct * 100
        if ex_long == ex_first:
            open_thr  = max(mean + OPEN_Z  * std, _floor)
            close_thr = max(mean + CLOSE_Z * std, 0.0)
        else:
            open_thr  = max(-(mean - OPEN_Z  * std), _floor)
            close_thr = max(-(mean - CLOSE_Z * std), 0.0)

        return open_thr, close_thr, entry.get("source", "unknown")

    # ── 自定义阈值管理 ────────────────────────────────────────────────

    def set_custom_threshold(self, symbol: str, ex_a: str, ex_b: str,
                             open_thr: float, close_thr: float) -> None:
        ex_first, ex_second = sorted([ex_a, ex_b])
        self._custom[(symbol, ex_first, ex_second)] = {"open": open_thr, "close": close_thr}
        logger.info(f"自定义阈值已设置：{symbol} {ex_first}/{ex_second} "
                    f"open={open_thr:.4f}% close={close_thr:.4f}%")

    def clear_custom_threshold(self, symbol: str, ex_a: str, ex_b: str) -> bool:
        ex_first, ex_second = sorted([ex_a, ex_b])
        removed = self._custom.pop((symbol, ex_first, ex_second), None)
        return removed is not None

    def list_custom_thresholds(self) -> list:
        return [
            {
                "symbol":     sym,
                "exchange_a": ex_a,
                "exchange_b": ex_b,
                "open_thr":   v["open"],
                "close_thr":  v["close"],
            }
            for (sym, ex_a, ex_b), v in self._custom.items()
        ]

    # ── 实时统计（price_snapshots）────────────────────────────────────

    async def get_spread_stats_realtime(
        self,
        symbol: str,
        exchange_a: str,
        exchange_b: str,
        days: int = RETENTION_DAYS,
    ) -> dict:
        """查询 price_snapshots，计算实时采集数据的价差统计"""
        from backend.core.market_data import ROUND_TRIP_FEE_PCT

        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        async with AsyncSessionLocal() as db:
            res_a = await db.execute(
                select(PriceSnapshot.recorded_at, PriceSnapshot.mid)
                .where(
                    PriceSnapshot.exchange == exchange_a,
                    PriceSnapshot.symbol   == symbol,
                    PriceSnapshot.recorded_at >= cutoff,
                    PriceSnapshot.mid.isnot(None),
                )
                .order_by(PriceSnapshot.recorded_at)
            )
            res_b = await db.execute(
                select(PriceSnapshot.recorded_at, PriceSnapshot.mid)
                .where(
                    PriceSnapshot.exchange == exchange_b,
                    PriceSnapshot.symbol   == symbol,
                    PriceSnapshot.recorded_at >= cutoff,
                    PriceSnapshot.mid.isnot(None),
                )
                .order_by(PriceSnapshot.recorded_at)
            )

        map_a = {r.recorded_at: r.mid for r in res_a.all()}
        map_b = {r.recorded_at: r.mid for r in res_b.all()}

        return _compute_stats(
            map_a, map_b, symbol, exchange_a, exchange_b,
            source="realtime", bucket_label="1m 实时快照",
        )

    # ── 历史统计（NAS CSV → fallback ohlcv_history）──────────────────

    async def get_spread_stats_historical(
        self,
        symbol: str,
        exchange_a: str,
        exchange_b: str,
        days: int = 90,
        return_history: bool = True,
    ) -> dict:
        """
        优先读取 NAS CSV（1m K 线）；NAS 不可用时 fallback 至 SQLite ohlcv_history。

        return_history=True：以 step=15（每 15 分钟一点）读取，history 数组约 8640 条/90天
        return_history=False：以 step=60（每小时一点）读取，仅用于后台统计，不含 history 数组
        chart 展示与 get_spread_stats() API 调用时用 True，_refresh_cache 后台用 False。
        """
        ex_a, ex_b = sorted([exchange_a, exchange_b])

        # ── 检查 NAS 历史缓存（TTL=1h），仅对含 history 的完整请求有效 ──
        if return_history:
            cache_key = (symbol, ex_a, ex_b)
            cached = self._hist_cache.get(cache_key)
            if cached:
                result, cached_at = cached
                age = (datetime.now(timezone.utc) - cached_at).total_seconds()
                if age < HIST_CACHE_TTL:
                    return result

        # ── 尝试 NAS CSV ─────────────────────────────────────────────
        from backend.core.nas_storage import get_nas
        nas = get_nas()

        if nas.is_available():
            since_ms = int(
                (datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000
            )
            step = 15 if return_history else 60

            map_a = nas.read_as_map(ex_a, symbol, since_ms=since_ms, step=step)
            map_b = nas.read_as_map(ex_b, symbol, since_ms=since_ms, step=step)

            if map_a and map_b:
                result = _compute_stats(
                    map_a, map_b, symbol, ex_a, ex_b,
                    source="historical",
                    bucket_label="1m NAS K线",
                )
                if not return_history:
                    result.pop("history", None)
                else:
                    # 写入 NAS hist 缓存
                    self._hist_cache[(symbol, ex_a, ex_b)] = (
                        result, datetime.now(timezone.utc)
                    )
                return result

        # ── Fallback：SQLite ohlcv_history（旧格式，1h K线） ─────────
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        async with AsyncSessionLocal() as db:
            res_a = await db.execute(
                select(OhlcvHistory.ts, OhlcvHistory.close_price)
                .where(
                    OhlcvHistory.exchange    == ex_a,
                    OhlcvHistory.symbol      == symbol,
                    OhlcvHistory.ts          >= cutoff,
                    OhlcvHistory.close_price.isnot(None),
                )
                .order_by(OhlcvHistory.ts)
            )
            res_b = await db.execute(
                select(OhlcvHistory.ts, OhlcvHistory.close_price)
                .where(
                    OhlcvHistory.exchange    == ex_b,
                    OhlcvHistory.symbol      == symbol,
                    OhlcvHistory.ts          >= cutoff,
                    OhlcvHistory.close_price.isnot(None),
                )
                .order_by(OhlcvHistory.ts)
            )

        map_a = {r.ts: r.close_price for r in res_a.all()}
        map_b = {r.ts: r.close_price for r in res_b.all()}

        result = _compute_stats(
            map_a, map_b, symbol, ex_a, ex_b,
            source="historical", bucket_label="1h SQLite K线",
        )
        if not return_history:
            result.pop("history", None)
        return result

    # ── 统一入口（供 API 调用，同时返回两份统计）──────────────────────

    async def get_spread_stats(
        self,
        symbol: str,
        exchange_a: str,
        exchange_b: str,
        days: int = RETENTION_DAYS,
    ) -> dict:
        """
        供 /spread-stats API 调用。
        同时返回 realtime / historical 两份独立统计，
        以及综合建议（active_source：优先用哪份）。
        exchange 顺序在此处规范化为字母序，保证结果一致。
        """
        # 统一字母序，与缓存 key 保持一致
        exchange_a, exchange_b = sorted([exchange_a, exchange_b])
        rt   = await self.get_spread_stats_realtime(symbol, exchange_a, exchange_b, days)
        hist = await self.get_spread_stats_historical(
            symbol, exchange_a, exchange_b, return_history=True
        )

        active = "realtime" if rt.get("sufficient") else (
                 "historical" if hist.get("sufficient") else "none")

        return {
            "symbol":        symbol,
            "exchange_a":    exchange_a,
            "exchange_b":    exchange_b,
            "active_source": active,
            "realtime":      rt,
            "historical":    hist,
            # 顶层字段 = 激活数据源的统计（方便旧调用方不改代码）
            **({k: v for k, v in (rt if active == "realtime" else hist).items()
                if k not in ("symbol", "exchange_a", "exchange_b")}
               if active != "none" else {}),
        }

    def get_sigma(self, symbol: str, ex_long: str, ex_short: str) -> Optional[float]:
        """同步读取缓存中该交易对的标准差 σ，供梯度加仓阈值计算"""
        ex_first, ex_second = sorted([ex_long, ex_short])
        entry = self._cache.get((symbol, ex_first, ex_second))
        if entry and entry.get("sufficient"):
            return entry.get("std")
        cached = self._hist_cache.get((symbol, ex_first, ex_second))
        if cached:
            result, _ = cached
            if result.get("sufficient"):
                return result.get("std")
        return None

    def compute_zscore(self, current: float, mean: float, std: float) -> Optional[float]:
        if std <= 0:
            return None
        return round((current - mean) / std, 2)


# ── 纯函数：给定两所的 {ts: mid} 字典，计算价差统计 ──────────────────────

def _compute_stats(
    map_a: dict,
    map_b: dict,
    symbol: str,
    exchange_a: str,
    exchange_b: str,
    source: str,
    bucket_label: str,
) -> dict:
    """
    有向价差统计：按字母序固定方向，spread = (price_b - price_a) / price_a × 100
    其中 exchange_a ≤ exchange_b（字母序）。正值 = b 比 a 贵，负值 = a 比 b 贵。
    这样时间序列保留符号，统计区间不会因正负对消而失真。
    """
    from backend.core.market_data import ROUND_TRIP_FEE_PCT

    # 保证字母顺序：exchange_a ≤ exchange_b，否则交换 map 与名称
    if exchange_a > exchange_b:
        exchange_a, exchange_b = exchange_b, exchange_a
        map_a, map_b = map_b, map_a

    common_ts = sorted(set(map_a) & set(map_b))
    n_common = len(common_ts)

    if n_common < 2:
        return {
            "symbol": symbol, "exchange_a": exchange_a, "exchange_b": exchange_b,
            "source": source, "n_samples": n_common, "sufficient": False,
            "message": f"[{source}] 数据积累中（{n_common}/{MIN_SAMPLES} 个{bucket_label}）",
        }

    spreads = []
    history = []
    for ts in common_ts:
        mid_a, mid_b = map_a[ts], map_b[ts]
        if not mid_a or mid_a <= 0:
            continue
        pct = (mid_b - mid_a) / mid_a * 100   # 有向：正 = b 贵，负 = a 贵
        spreads.append(pct)
        history.append({"ts": ts.isoformat(), "pct": round(pct, 5),
                         "mid_a": round(mid_a, 8), "mid_b": round(mid_b, 8)})

    n = len(spreads)
    if n < 2:
        return {"source": source, "n_samples": n, "sufficient": False,
                "message": f"[{source}] 对齐数据点不足"}

    mean     = sum(spreads) / n
    variance = sum((x - mean) ** 2 for x in spreads) / n
    std      = math.sqrt(variance) if variance > 0 else 0.0
    sorted_s = sorted(spreads)

    def pct_ile(p):
        idx = p / 100 * (n - 1)
        lo, hi = int(idx), min(int(idx) + 1, n - 1)
        return sorted_s[lo] + (sorted_s[hi] - sorted_s[lo]) * (idx - lo)

    from backend.config.settings import settings as _settings
    # 成本底线 = 手续费 + 滑点，与策略全局最小阈值对齐（min_spread_pct 已含费率+滑点估算）
    min_open_floor = _settings.min_spread_pct * 100   # 0.003 → 0.3%

    open_threshold        = max(mean + OPEN_Z  * std,  min_open_floor)
    open_threshold_lower  = min(mean - OPEN_Z  * std, -min_open_floor)
    close_threshold       = max(mean + CLOSE_Z * std,  0.0)
    close_threshold_lower = min(mean - CLOSE_Z * std,  0.0)

    return {
        "symbol":                symbol,
        "exchange_a":            exchange_a,
        "exchange_b":            exchange_b,
        "source":                source,
        "bucket_label":          bucket_label,
        "n_samples":             n,
        "sufficient":            n >= MIN_SAMPLES,
        "window_days":           int((common_ts[-1] - common_ts[0]).total_seconds() / 86400) if n >= 2 else 0,
        "mean":                  round(mean, 5),
        "std":                   round(std, 5),
        "p10":                   round(pct_ile(10), 5),
        "p25":                   round(pct_ile(25), 5),
        "p50":                   round(pct_ile(50), 5),
        "p75":                   round(pct_ile(75), 5),
        "p90":                   round(pct_ile(90), 5),
        "open_threshold":        round(open_threshold,        5),
        "open_threshold_lower":  round(open_threshold_lower,  5),
        "close_threshold":       round(close_threshold,       5),
        "close_threshold_lower": round(close_threshold_lower, 5),
        "min_open_floor":        round(min_open_floor,        5),
        "open_z":                OPEN_Z,
        "close_z":               CLOSE_Z,
        "history":               history,
    }


spread_stats = SpreadStatsService()
