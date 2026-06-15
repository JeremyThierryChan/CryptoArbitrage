import logging
from itertools import combinations
from backend.strategies.base import BaseStrategy, Opportunity
from backend.database.models import StrategyType
from backend.core.exchange_manager import exchange_manager
from backend.core.market_data import market_data, ROUND_TRIP_FEE_PCT, PAPER_ROUND_TRIP_COST_PCT
from backend.config.settings import settings as _settings
from backend.core.spread_stats import spread_stats
from backend.config.settings import settings

logger = logging.getLogger(__name__)


class SpreadStrategy(BaseStrategy):
    """
    跨所价差套利：同一合约在交易所 A 价格高、B 价格低时，
    在 A 做空、在 B 做多，等价差收敛后平仓。

    开平仓阈值优先使用动态统计值（μ±kσ，来自 7 天历史快照）；
    数据不足时 fallback 到全局固定配置。
    """

    name = StrategyType.SPREAD

    def _get_thresholds(self, symbol: str, ex_long: str, ex_short: str):
        """
        返回 (open_thr, close_thr, mode)。
        mode: 'dynamic' 表示用了统计阈值，'fixed' 表示 fallback。

        close_thr 强制满足：open_thr - close_thr > total_cost，
        保证平仓时捕获的价差至少能覆盖手续费 + 滑点。
        """
        total_cost = PAPER_ROUND_TRIP_COST_PCT if _settings.paper_mode else ROUND_TRIP_FEE_PCT
        dynamic = spread_stats.get_thresholds(symbol, ex_long, ex_short)
        if dynamic:
            open_thr, close_thr, source = dynamic
        else:
            open_thr  = settings.min_spread_pct * 100
            close_thr = open_thr * 0.3
            source    = "fixed"

        # 平仓线上限：留出足够空间覆盖成本，buffer = 20% 的开仓阈值
        max_close_thr = open_thr - total_cost - open_thr * 0.20
        close_thr = min(close_thr, max(0.0, max_close_thr))
        return open_thr, close_thr, source

    def _effective_open(self, open_thr: float) -> float:
        """开仓有效阈值：自定义阈值与往返手续费取较大值"""
        return max(open_thr, ROUND_TRIP_FEE_PCT)

    async def scan(self, symbols: list[str]) -> list[Opportunity]:
        active = exchange_manager.active_exchanges()
        if len(active) < 2:
            return []

        opportunities = []
        for symbol in symbols:
            for ex_a, ex_b in combinations(active, 2):
                bid_a = market_data.get_bid(ex_a, symbol)
                ask_a = market_data.get_ask(ex_a, symbol)
                bid_b = market_data.get_bid(ex_b, symbol)
                ask_b = market_data.get_ask(ex_b, symbol)

                if not all([bid_a, ask_a, bid_b, ask_b]):
                    continue

                for spread_pct, ex_long, ex_short, p_long, p_short in [
                    ((bid_a - ask_b) / ask_b * 100, ex_b, ex_a, ask_b, bid_a),
                    ((bid_b - ask_a) / ask_a * 100, ex_a, ex_b, ask_a, bid_b),
                ]:
                    open_thr, _, mode = self._get_thresholds(symbol, ex_long, ex_short)
                    eff_open = self._effective_open(open_thr)

                    if spread_pct >= eff_open:
                        # 评分用「超出阈值的幅度」而非原始 spread，使不同阈值品种可公平比较
                        excess = spread_pct - eff_open
                        opp = Opportunity(
                            strategy=StrategyType.SPREAD,
                            symbol=symbol,
                            exchange_long=ex_long,
                            exchange_short=ex_short,
                            expected_profit_pct=spread_pct / 100,
                            price_long=p_long,
                            price_short=p_short,
                            score=excess * 1000,
                        )
                        opportunities.append(opp)
                        logger.debug(
                            f"[价差/{mode}] {symbol} {ex_long}↔{ex_short} "
                            f"spread={spread_pct:.3f}%  thr={eff_open:.4f}%  excess={excess:.4f}%"
                        )

        return sorted(opportunities, key=lambda o: o.score, reverse=True)

    async def should_close(self, trade: dict) -> tuple[bool, str]:
        symbol   = trade["symbol"]
        ex_long  = trade["exchange_long"]
        ex_short = trade["exchange_short"]

        ask_long  = market_data.get_ask(ex_long,  symbol)
        bid_short = market_data.get_bid(ex_short, symbol)

        if not ask_long or not bid_short:
            return False, ""

        current_spread_pct = (bid_short - ask_long) / min(bid_short, ask_long) * 100
        _, close_thr, mode = self._get_thresholds(symbol, ex_long, ex_short)

        if settings.spread_close_mode == "aggressive":
            # 激进模式：等价差穿越到对侧平仓线才平，捕捉完整震荡周期
            # 兜底：价差已接近 0（< close_thr × 0.1）也平仓，避免无限持仓
            target = -close_thr
            near_zero = close_thr * 0.1
            if current_spread_pct <= target:
                return True, (
                    f"价差已穿越对侧 {current_spread_pct:.3f}% ≤ {target:.4f}% [激进/{mode}]"
                )
            if current_spread_pct <= near_zero:
                return True, (
                    f"价差已归零 {current_spread_pct:.3f}% ≤ {near_zero:.4f}% [激进兜底/{mode}]"
                )
        else:
            # 保守模式（默认）：价差回归同侧平仓线即平
            if current_spread_pct <= close_thr:
                return True, (
                    f"价差已收敛 {current_spread_pct:.3f}% ≤ {close_thr:.4f}% [保守/{mode}]"
                )
        return False, ""
