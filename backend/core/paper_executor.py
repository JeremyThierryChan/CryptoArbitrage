"""
模拟盘订单执行器。

用真实行情（market_data bid/ask）模拟成交，加入固定滑点和手续费。
接口与 OrderExecutor 完全相同，runner/risk_manager 无感知切换。
"""
import logging
from backend.core.market_data import market_data
from backend.core.paper_balance import paper_balance
from backend.core.order_executor import LegResult

logger = logging.getLogger(__name__)

PAPER_SLIPPAGE   = 0.0003   # 每腿 0.03% 滑点（模拟市场冲击）
PAPER_TAKER_FEE  = 0.0005   # 每腿 0.05% 手续费（与真实 taker 费相同）


class PaperOrderExecutor:
    """模拟下单引擎，所有订单立即以当前 bid/ask 成交"""

    async def open_arbitrage(
        self,
        exchange_long: str,
        exchange_short: str,
        symbol: str,
        size: float,
        spread_pct: float,
    ) -> tuple[LegResult, LegResult]:
        ask = market_data.get_ask(exchange_long,  symbol)
        bid = market_data.get_bid(exchange_short, symbol)

        if not ask or not bid:
            err = f"[模拟盘] 行情数据不可用 ({symbol})"
            logger.warning(err)
            return LegResult(False, error=err), LegResult(False, error=err)

        # 开多：买入 → 付 ask + 滑点
        fill_long  = ask * (1 + PAPER_SLIPPAGE)
        fee_long   = fill_long  * size * PAPER_TAKER_FEE

        # 开空：卖出 → 得 bid - 滑点
        fill_short = bid * (1 - PAPER_SLIPPAGE)
        fee_short  = fill_short * size * PAPER_TAKER_FEE

        # 锁定虚拟余额（名义价值 + 手续费）
        paper_balance.reserve(exchange_long,  fill_long  * size, fee_long)
        paper_balance.reserve(exchange_short, fill_short * size, fee_short)

        logger.info(
            f"[模拟盘] 开仓 {symbol} "
            f"long@{fill_long:.4f} short@{fill_short:.4f} size={size}"
        )
        return (
            LegResult(success=True, order_id="paper-long",
                      avg_price=fill_long,  filled=size, fee_usd=fee_long),
            LegResult(success=True, order_id="paper-short",
                      avg_price=fill_short, filled=size, fee_usd=fee_short),
        )

    async def close_arbitrage(
        self,
        exchange_long: str,
        exchange_short: str,
        symbol: str,
        size: float,
        spread_pct: float,
    ) -> tuple[LegResult, LegResult]:
        # 平多：卖出 → 得 bid - 滑点
        bid = market_data.get_bid(exchange_long,  symbol) \
              or market_data.get_mid(exchange_long,  symbol) or 0.0
        # 平空：买入 → 付 ask + 滑点
        ask = market_data.get_ask(exchange_short, symbol) \
              or market_data.get_mid(exchange_short, symbol) or 0.0

        fill_long_exit  = bid * (1 - PAPER_SLIPPAGE) if bid else 0.0
        fill_short_exit = ask * (1 + PAPER_SLIPPAGE) if ask else 0.0
        fee_long  = fill_long_exit  * size * PAPER_TAKER_FEE
        fee_short = fill_short_exit * size * PAPER_TAKER_FEE

        logger.info(
            f"[模拟盘] 平仓 {symbol} "
            f"long@{fill_long_exit:.4f} short@{fill_short_exit:.4f}"
        )
        return (
            LegResult(success=True, order_id="paper-long-close",
                      avg_price=fill_long_exit,  filled=size, fee_usd=fee_long),
            LegResult(success=True, order_id="paper-short-close",
                      avg_price=fill_short_exit, filled=size, fee_usd=fee_short),
        )

    async def _normalize_size(self, ex_long, ex_short, symbol, size) -> float:
        # 模拟盘跳过精度归一化（无交易所市场数据约束）
        return size

    async def _emergency_close(self, exchange, symbol, side, size):
        logger.warning(f"[模拟盘] 紧急平仓（模拟）: {exchange} {side} {symbol} {size}")


paper_executor = PaperOrderExecutor()
