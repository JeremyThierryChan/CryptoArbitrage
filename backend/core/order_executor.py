import asyncio
import math
import logging
from typing import Optional
from backend.core.exchange_manager import exchange_manager
from backend.core.market_data import market_data
from backend.config.settings import settings

logger = logging.getLogger(__name__)


class LegResult:
    def __init__(self, success: bool, order_id: str = "", avg_price: float = 0.0,
                 filled: float = 0.0, fee_usd: float = 0.0, error: str = ""):
        self.success = success
        self.order_id = order_id
        self.avg_price = avg_price
        self.filled = filled
        self.fee_usd = fee_usd
        self.error = error


class OrderExecutor:
    """
    自适应下单引擎。
    - 价差小 → 挂 Maker 限价单，等待成交
    - 价差大 → 直接 Taker 市价单
    两腿等量，先下两单，若任一腿失败立刻撤销另一腿。
    """

    async def open_arbitrage(
        self,
        exchange_long: str,
        exchange_short: str,
        symbol: str,
        size: float,
        spread_pct: float,
    ) -> tuple[LegResult, LegResult]:
        # 跨所精度归一化：取两所中更严格的 step，确保两腿等量且均可成交
        size = await self._normalize_size(exchange_long, exchange_short, symbol, size)
        if size <= 0:
            err = "归一化后仓位为 0（精度/最小量约束）"
            return LegResult(False, error=err), LegResult(False, error=err)

        use_maker = spread_pct < settings.maker_spread_threshold

        long_task  = asyncio.create_task(self._place_order(exchange_long,  symbol, "buy",  size, use_maker))
        short_task = asyncio.create_task(self._place_order(exchange_short, symbol, "sell", size, use_maker))

        long_result, short_result = await asyncio.gather(long_task, short_task, return_exceptions=True)

        if isinstance(long_result,  Exception): long_result  = LegResult(False, error=str(long_result))
        if isinstance(short_result, Exception): short_result = LegResult(False, error=str(short_result))

        # 任一腿失败 → 撤销另一腿已成交部分
        if not long_result.success  and short_result.success and short_result.filled > 0:
            await self._emergency_close(exchange_short, symbol, "buy",  short_result.filled)
        if not short_result.success and long_result.success  and long_result.filled  > 0:
            await self._emergency_close(exchange_long,  symbol, "sell", long_result.filled)

        return long_result, short_result

    async def close_arbitrage(
        self,
        exchange_long: str,
        exchange_short: str,
        symbol: str,
        size: float,
        spread_pct: float,
    ) -> tuple[LegResult, LegResult]:
        use_maker = spread_pct < settings.maker_spread_threshold

        r1, r2 = await asyncio.gather(
            asyncio.create_task(self._place_order(exchange_long,  symbol, "sell", size, use_maker, reduce_only=True)),
            asyncio.create_task(self._place_order(exchange_short, symbol, "buy",  size, use_maker, reduce_only=True)),
            return_exceptions=True,
        )
        if isinstance(r1, Exception): r1 = LegResult(False, error=str(r1))
        if isinstance(r2, Exception): r2 = LegResult(False, error=str(r2))
        return r1, r2

    # ── 精度归一化 ────────────────────────────────────────────────────────────

    async def _normalize_size(
        self, ex_long: str, ex_short: str, symbol: str, size: float
    ) -> float:
        """
        取两所中更严格的 step size，向下取整，确保两腿以完全相同的 base-currency
        数量下单，同时满足双侧最小下单量要求。
        """
        step_size = 0.0
        min_amount = 0.0

        for ex_name in (ex_long, ex_short):
            ex = exchange_manager.get_exchange(ex_name)
            if not ex:
                continue
            market = (ex.markets or {}).get(symbol) or {}
            limits    = market.get("limits")    or {}
            precision = market.get("precision") or {}

            # Step size：优先 precision.amount（小数位数），其次 limits.amount.step
            amt_prec = precision.get("amount")
            if amt_prec is not None:
                step_i = 10 ** (-int(amt_prec))
            else:
                step_i = (limits.get("amount") or {}).get("step") or 0.0

            step_size  = max(step_size,  step_i)
            min_i      = (limits.get("amount") or {}).get("min") or 0.0
            min_amount = max(min_amount, min_i)

        if step_size > 0:
            size = math.floor(size / step_size) * step_size
            # 修正浮点误差（如 0.009999999 → 0.01）
            size = round(size, 10)

        if size < min_amount or size <= 0:
            logger.warning(
                f"[精度] {symbol} 归一化后 size={size} < 最小量={min_amount}，放弃开仓"
            )
            return 0.0

        logger.debug(f"[精度] {symbol} size={size} step={step_size} min={min_amount}")
        return size

    # ── 单腿下单 ──────────────────────────────────────────────────────────────

    async def _place_order(
        self, exchange: str, symbol: str, side: str,
        size: float, use_maker: bool, reduce_only: bool = False
    ) -> LegResult:
        ex = exchange_manager.get_exchange(exchange)
        if not ex:
            return LegResult(False, error=f"{exchange} 未连接")

        # 再次对齐当前交易所自身精度（open 已归一化，此处作最终保险）
        try:
            size = float(ex.amount_to_precision(symbol, size))
        except Exception:
            pass

        order_type = "limit" if use_maker else "market"
        price = None

        if use_maker:
            price = market_data.get_bid(exchange, symbol) if side == "buy" \
                    else market_data.get_ask(exchange, symbol)
            if not price:
                order_type = "market"

        params = {}
        if reduce_only:
            params["reduceOnly"] = True

        try:
            if order_type == "market":
                order = await ex.create_market_order(symbol, side, size, params=params)
            else:
                order = await ex.create_limit_order(symbol, side, size, price, params=params)

            filled_order = await self._wait_fill(ex, order["id"], symbol)
            avg_price = filled_order.get("average") or filled_order.get("price") or price or 0
            filled_amt = filled_order.get("filled", size)
            fee = filled_order.get("fee", {}).get("cost", 0.0) if filled_order.get("fee") else 0.0

            return LegResult(
                success=True,
                order_id=order["id"],
                avg_price=avg_price,
                filled=filled_amt,
                fee_usd=float(fee),
            )
        except Exception as e:
            logger.error(f"{exchange} 下单失败 ({side} {symbol}): {e}")
            return LegResult(False, error=str(e))

    async def _wait_fill(self, ex, order_id: str, symbol: str, timeout: int = None) -> dict:
        timeout = timeout or settings.order_timeout_seconds
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            order = await ex.fetch_order(order_id, symbol)
            if order["status"] in ("closed", "canceled"):
                return order
            await asyncio.sleep(0.2)
        try:
            await ex.cancel_order(order_id, symbol)
        except Exception:
            pass
        return await ex.fetch_order(order_id, symbol)

    async def _emergency_close(self, exchange: str, symbol: str, side: str, size: float):
        """紧急平仓（单腿失败时对冲另一腿）"""
        ex = exchange_manager.get_exchange(exchange)
        if not ex:
            return
        try:
            await ex.create_market_order(symbol, side, size, params={"reduceOnly": True})
            logger.warning(f"紧急平仓: {exchange} {side} {symbol} size={size}")
        except Exception as e:
            logger.error(f"紧急平仓失败: {e}")


order_executor = OrderExecutor()
