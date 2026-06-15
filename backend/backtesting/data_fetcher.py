import asyncio
import logging
import json
from pathlib import Path
from datetime import datetime, timezone
import ccxt.async_support as ccxt

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "historical"


class HistoricalDataFetcher:
    """从交易所免费接口拉取 OHLCV 历史数据并缓存到本地"""

    async def fetch_ohlcv(
        self,
        exchange_id: str,
        symbol: str,
        timeframe: str = "1h",
        since: datetime = None,
        limit: int = 1000,
    ) -> list[dict]:
        cache_file = DATA_DIR / f"{exchange_id}_{symbol.replace('/', '_').replace(':', '_')}_{timeframe}.json"

        if cache_file.exists():
            with open(cache_file) as f:
                cached = json.load(f)
            logger.info(f"使用缓存数据: {cache_file.name} ({len(cached)} 条)")
            return cached

        return await self._fetch_from_exchange(exchange_id, symbol, timeframe, since, limit, cache_file)

    async def _fetch_from_exchange(
        self, exchange_id: str, symbol: str, timeframe: str,
        since: datetime, limit: int, cache_file: Path
    ) -> list[dict]:
        exchange_class = getattr(ccxt, exchange_id, None)
        if not exchange_class:
            raise ValueError(f"不支持的交易所: {exchange_id}")

        ex = exchange_class({"enableRateLimit": True, "options": {"defaultType": "swap"}})
        try:
            since_ms = int(since.timestamp() * 1000) if since else None
            all_candles = []
            fetched = 0

            while True:
                candles = await ex.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=limit)
                if not candles:
                    break
                all_candles.extend(candles)
                fetched += len(candles)
                if len(candles) < limit:
                    break
                since_ms = candles[-1][0] + 1
                await asyncio.sleep(ex.rateLimit / 1000)

            records = [
                {
                    "timestamp": c[0],
                    "open": c[1],
                    "high": c[2],
                    "low": c[3],
                    "close": c[4],
                    "volume": c[5],
                    "datetime": datetime.fromtimestamp(c[0] / 1000, tz=timezone.utc).isoformat(),
                }
                for c in all_candles
            ]

            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with open(cache_file, "w") as f:
                json.dump(records, f)

            logger.info(f"拉取完成: {exchange_id} {symbol} {timeframe} ({len(records)} 条)")
            return records
        finally:
            await ex.close()


data_fetcher = HistoricalDataFetcher()
