import asyncio
import logging
from backend.core.exchange_manager import exchange_manager
from backend.config.settings import settings
from backend.core.market_data import market_data

logger = logging.getLogger(__name__)


class ContractScanner:
    """
    扫描所有启用交易所的公共永续合约。
    公共 = 在全部启用交易所中均存在，按 24h 交易量过滤。
    """

    def __init__(self):
        self._common_symbols: list[str] = []
        self._symbol_info: dict[str, dict] = {}  # symbol -> {exchange: market_info}

    async def scan(self) -> list[str]:
        active = exchange_manager.active_exchanges()
        if len(active) < 2:
            logger.warning("启用交易所少于 2 个，无法扫描公共合约")
            return []

        exchange_symbols: dict[str, set] = {}

        for ex_name in active:
            ex = exchange_manager.get_exchange(ex_name)
            if not ex:
                continue
            try:
                symbols = set()
                for sym, market in ex.markets.items():
                    if not market.get("swap"):
                        continue
                    if not market.get("active", True):
                        continue
                    quote = market.get("quote", "")
                    if quote not in ("USDT", "USDC"):
                        continue
                    # 标准化 symbol 格式：BASE/USDT:USDT
                    base = market.get("base", "")
                    if base:
                        symbols.add(f"{base}/USDT:USDT")
                exchange_symbols[ex_name] = symbols
                logger.info(f"  {ex_name}: {len(symbols)} 个永续合约")
            except Exception as e:
                logger.error(f"扫描 {ex_name} 失败: {e}")

        if not exchange_symbols:
            return []

        # 取并集：在任意 ≥2 个交易所上市的合约才有套利价值
        all_symbols = set.union(*exchange_symbols.values())
        # 统计每个 symbol 在多少个交易所上市
        coverage = {
            sym: sum(1 for ex_syms in exchange_symbols.values() if sym in ex_syms)
            for sym in all_symbols
        }
        multi = {sym for sym, cnt in coverage.items() if cnt >= 2}
        logger.info(
            f"并集品种: {len(all_symbols)}，其中 ≥2 所上市: {len(multi)}"
        )

        qualified = await self._filter_by_volume_any(list(multi), exchange_symbols.keys())
        self._common_symbols = sorted(qualified)
        logger.info(f"过滤后符合条件合约: {len(self._common_symbols)}")
        return self._common_symbols

    async def _filter_by_volume_any(self, symbols: list[str], exchanges) -> list[str]:
        """
        保留在 ≥2 个交易所成交量均 >= min_volume_usd 的 symbol。
        确保套利两条腿都有足够流动性。
        """
        sym_set = set(symbols)
        # symbol -> 达标交易所数量
        qualified_count: dict[str, int] = {}
        any_volume_data = False

        for ex_name in exchanges:
            ex = exchange_manager.get_market_data_exchange(ex_name)
            if not ex:
                continue
            try:
                tickers = await ex.fetch_tickers()
                for sym, ticker in tickers.items():
                    if sym not in sym_set:
                        continue
                    vol = float(ticker.get("quoteVolume") or 0)
                    if vol > 0:
                        any_volume_data = True
                    if vol >= settings.min_volume_usd:
                        qualified_count[sym] = qualified_count.get(sym, 0) + 1
            except Exception as e:
                logger.warning(f"批量获取 ticker 失败（{ex_name}），跳过: {e}")

        if not any_volume_data:
            logger.info(
                "行情数据无成交量（测试网 / fetch_bids_asks 模式），"
                f"跳过流动性过滤，保留全部 {len(symbols)} 个合约"
            )
            return symbols

        qualified = [sym for sym, cnt in qualified_count.items() if cnt >= 2]
        logger.info(
            f"流动性过滤（>{settings.min_volume_usd/1e6:.0f}M USD/天，≥2 所达标）: "
            f"{len(symbols)} → {len(qualified)} 个合约"
        )
        return qualified

    def get_common_symbols(self) -> list[str]:
        return self._common_symbols

    async def run_loop(self):
        while True:
            await asyncio.sleep(settings.scan_interval_seconds)
            symbols = await self.scan()
            if symbols:
                market_data.update_symbols(symbols)



scanner = ContractScanner()
