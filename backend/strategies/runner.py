"""
策略运行器：每对交易所最多同时持仓 max_positions_per_pair 笔（梯度开仓），多对可并行。
轮询 → 扫描最优未达上限交易对机会 → 开仓 → 各持仓独立监控 → 平仓 → 循环
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from backend.config.settings import settings
from backend.core.scanner import scanner
from backend.core.market_data import market_data, ROUND_TRIP_FEE_PCT
from backend.core.order_executor import order_executor
from backend.core.paper_executor import paper_executor
from backend.core.paper_balance import paper_balance
from backend.core.risk_manager import risk_manager
from backend.core.spread_stats import spread_stats
from backend.strategies.base import Opportunity
from backend.strategies.spread import SpreadStrategy
from backend.database.models import ArbitrageTrade, Order, ArbitrageStatus, OrderSide, OrderStatus
from backend.database.db import AsyncSessionLocal

logger = logging.getLogger(__name__)


def _pair_key(ex_a: str, ex_b: str) -> str:
    """字母序排列的交易所对 key，保证 (A,B) == (B,A)"""
    return "|".join(sorted([ex_a, ex_b]))


def _all_trades(active_trades: dict) -> list:
    """将 {key: [trade, ...]} 展平为一维列表"""
    return [t for positions in active_trades.values() for t in positions]


def _parse_gradient_ratios(ratio_str: str) -> list[float]:
    """将 '1,2,4,8' 解析并归一化为各槽占总仓位的比例，使之和为 1.0"""
    parts = [float(x.strip()) for x in ratio_str.split(",") if x.strip()]
    if not parts:
        return [1.0]
    total = sum(parts)
    return [p / total for p in parts]


class StrategyRunner:

    def __init__(self):
        self._strategies = {
            "spread": SpreadStrategy(),
        }
        self._enabled_strategies: set[str] = {"spread"}
        self._running = False
        # key = pair_key(ex_long, ex_short), value = list of trade dicts（梯度仓位列表）
        self._active_trades: dict[str, list[dict]] = {}
        self._status = "idle"   # idle | scanning | trading | monitoring
        self._notify_fn = None
        self._loop_task: Optional[asyncio.Task] = None

    @property
    def _executor(self):
        return paper_executor if settings.paper_mode else order_executor

    def set_notify(self, fn):
        self._notify_fn = fn

    def enable_strategy(self, name: str):
        self._enabled_strategies.add(name)

    def disable_strategy(self, name: str):
        self._enabled_strategies.discard(name)

    def _refresh_status(self):
        has_trades = any(self._active_trades.values())
        if has_trades:
            self._status = "trading" if self._running else "monitoring"
        else:
            self._status = "scanning" if self._running else "idle"

    def get_status(self) -> dict:
        all_t = _all_trades(self._active_trades)
        status = {
            "running": self._running,
            "status": self._status,
            "active_trade_count": len(all_t),
            "active_trade_ids": [t["id"] for t in all_t],
            "enabled_strategies": list(self._enabled_strategies),
            "position_size_pct": settings.position_size_pct,
            "balance_imbalance_threshold": settings.balance_imbalance_threshold,
            "max_notional_usd": settings.max_notional_usd,
            "max_loss_pct": settings.max_loss_pct,
            "max_hold_hours": settings.max_hold_hours,
            "paper_mode": settings.paper_mode,
            "paper_initial_balance_usd": settings.paper_initial_balance_usd,
            "max_positions_per_pair": settings.max_positions_per_pair,
            "trading_mode": settings.trading_mode,
            "live_trading_armed": settings.live_trading_armed,
        }
        if settings.paper_mode:
            status["paper_balances"] = paper_balance.snapshot()
        return status

    async def start(self):
        if self._running:
            return
        self._running = True
        await self._recover_active_trades()
        self._refresh_status()
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._loop())
        logger.info("策略运行器已启动")

    async def _recover_active_trades(self):
        """重启后从数据库恢复所有未平仓交易"""
        try:
            async with AsyncSessionLocal() as db:
                result = await db.execute(
                    select(ArbitrageTrade)
                    .where(
                        ArbitrageTrade.status == ArbitrageStatus.ACTIVE,
                        ArbitrageTrade.is_paper == False,
                    )
                    .order_by(ArbitrageTrade.opened_at.asc())
                )
                trades = result.scalars().all()
                for trade in trades:
                    key = _pair_key(trade.exchange_long, trade.exchange_short)
                    nv_long  = trade.notional_value or 0.0
                    size_    = trade.position_size or 0.0
                    nv_short = (trade.entry_price_short or 0.0) * size_ or nv_long
                    trade_dict = {
                        "id":                   trade.id,
                        "strategy":             trade.strategy,
                        "symbol":               trade.symbol,
                        "exchange_long":        trade.exchange_long,
                        "exchange_short":       trade.exchange_short,
                        "entry_price_long":     trade.entry_price_long,
                        "entry_price_short":    trade.entry_price_short,
                        "position_size":        size_,
                        "notional_value":       nv_long,
                        "notional_value_short": nv_short,
                        "opened_at":            trade.opened_at,
                        "is_paper":             bool(trade.is_paper),
                    }
                    self._active_trades.setdefault(key, []).append(trade_dict)
                    logger.warning(
                        f"[恢复] #{trade.id}: {trade.symbol} "
                        f"{trade.exchange_long}↔{trade.exchange_short}"
                    )
                if trades and self._notify_fn:
                    ids = [t.id for t in trades]
                    await self._notify_fn(
                        f"⚠️ 重启恢复 {len(trades)} 笔持仓 {ids}\n请核对交易所实际持仓"
                    )
        except Exception as e:
            logger.error(f"[恢复] 活跃交易加载失败: {e}")

    async def stop(self):
        self._running = False
        total = sum(len(v) for v in self._active_trades.values())
        if total:
            self._status = "monitoring"
            logger.warning(
                f"[停止] 有 {total} 笔活跃仓位，"
                "停止扫描新机会，继续监控现有仓位直至全部平仓"
            )
        else:
            self._status = "idle"
            logger.info("策略运行器已停止")

    async def discard_paper_trades(self):
        """将数据库中所有 ACTIVE 的 paper 仓位标记为丢弃，并清空内存。
        仅在重置虚拟余额时调用——这些仓位不会真实平仓，只是被遗弃。"""
        discarded = 0
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(ArbitrageTrade).where(
                    ArbitrageTrade.status == ArbitrageStatus.ACTIVE,
                    ArbitrageTrade.is_paper == True,
                )
            )
            for row in result.scalars().all():
                row.status = ArbitrageStatus.CLOSED
                row.stop_reason = "虚拟余额重置，仓位丢弃"
                row.closed_at = datetime.utcnow()
                discarded += 1
            await db.commit()
        # 清空内存中的 paper 仓位
        paper_keys = [
            k for k, trades in self._active_trades.items()
            if any(t.get("is_paper") for t in trades)
        ]
        for k in paper_keys:
            self._active_trades.pop(k, None)
        self._refresh_status()
        if discarded:
            logger.warning(f"[重置] 已丢弃 {discarded} 笔 paper 仓位（非真实平仓）")
        return discarded

    async def force_close(self, trade_id: int) -> dict:
        """强制平仓指定 trade_id 的仓位"""
        trade = next(
            (t for positions in self._active_trades.values() for t in positions
             if t["id"] == trade_id),
            None
        )
        if not trade:
            return {"success": False, "error": f"未找到活跃仓位 #{trade_id}"}

        symbol   = trade["symbol"]
        ex_long  = trade["exchange_long"]
        ex_short = trade["exchange_short"]
        key      = _pair_key(ex_long, ex_short)

        current_long  = market_data.get_bid(ex_long,  symbol) or 0
        current_short = market_data.get_ask(ex_short, symbol) or 0
        _, pnl_pct = risk_manager.check_loss(
            trade["entry_price_long"], trade["entry_price_short"],
            current_long, current_short, trade["position_size"],
        )

        spread_pct = (
            abs(current_short - current_long) / min(current_short, current_long)
            if current_long and current_short else 0.0
        )
        lr, sr = await self._executor.close_arbitrage(
            ex_long, ex_short, symbol, trade["position_size"], spread_pct
        )

        save_ok = True
        try:
            await self._save_trade_close(trade, lr, sr, pnl_pct, "手动强制平仓")
        except Exception as e:
            save_ok = False
            logger.error(f"[强制平仓] #{trade_id} 保存失败（仓位仍会从内存移除）: {e}")
        finally:
            # 无论保存是否成功，都从内存中移除，防止僵尸持仓
            self._active_trades[key] = [
                t for t in self._active_trades.get(key, []) if t["id"] != trade_id
            ]
            if not self._active_trades.get(key):
                self._active_trades.pop(key, None)
            self._refresh_status()

        if self._notify_fn:
            await self._notify_fn(
                f"🛑 手动强制平仓 #{trade_id}\n{symbol}\n"
                f"多: {ex_long}  空: {ex_short}\n"
                f"盈亏: {pnl_pct:.2%}"
            )

        logger.warning(f"[强制平仓] #{trade_id} {symbol} 完成，盈亏 {pnl_pct:.2%}")
        return {
            "success":     save_ok,
            "long_ok":     lr.success,
            "short_ok":    sr.success,
            "pnl_pct":     round(pnl_pct * 100, 3),
            "long_error":  lr.error if not lr.success else None,
            "short_error": sr.error if not sr.success else None,
        }

    async def _loop(self):
        while self._running or any(self._active_trades.values()):
            try:
                if self._active_trades:
                    await self._monitor_all()
                if self._running:
                    await self._find_and_open()
            except Exception as e:
                logger.error(f"运行器异常: {e}", exc_info=True)
            await asyncio.sleep(settings.strategy_check_interval)
        self._status = "idle"
        self._loop_task = None
        logger.info("策略运行器已闲置（所有持仓已平仓）")

    # ── 扫描并开仓 ────────────────────────────────────────────────
    async def _find_and_open(self):
        # 实盘安全闸：trading_mode=live 但未武装时，扫描照常但绝不下真实单
        if (
            not settings.paper_mode
            and settings.trading_mode == "live"
            and not settings.live_trading_armed
        ):
            logger.debug("[实盘未武装] 跳过开仓——请在策略页开启『允许实盘下单』总开关")
            return

        symbols = scanner.get_common_symbols()
        if not symbols:
            return

        # 找得分最高、且对应交易所对未达梯度上限的机会
        # 每个交易所同一时间只能参与一个交易对（同一对加仓不算）
        from backend.core.exchange_manager import exchange_manager
        active_exchanges = set(exchange_manager.active_exchanges())

        best: Optional[Opportunity] = None
        for name, strategy in self._strategies.items():
            if name not in self._enabled_strategies:
                continue
            opps = await strategy.scan(symbols)  # 已按 score 降序排列
            for opp in opps:
                # 只考虑当前已连接的交易所
                if opp.exchange_long not in active_exchanges or opp.exchange_short not in active_exchanges:
                    continue
                # 禁止 testnet 与真实盘跨所配对（价格体系不同，价差无意义）。
                # 模拟盘下所有行情均来自主网公开实例（价格一致），不受交易连接的 testnet 标志影响，故跳过该限制。
                if (
                    not settings.paper_mode
                    and exchange_manager.is_testnet(opp.exchange_long) != exchange_manager.is_testnet(opp.exchange_short)
                ):
                    continue
                key = _pair_key(opp.exchange_long, opp.exchange_short)
                existing = self._active_trades.get(key, [])
                # 同一交易所对只能同时交易同一品种（梯度加仓逻辑）
                if existing and existing[0]["symbol"] != opp.symbol:
                    continue
                n_existing = len(existing)
                if n_existing >= settings.max_positions_per_pair:
                    continue  # 已达最大梯度仓位数
                # 检查：任一腿的交易所是否已在其他交易对中被占用
                occupied = {
                    ex
                    for k, positions in self._active_trades.items()
                    if k != key
                    for t in positions
                    for ex in [t["exchange_long"], t["exchange_short"]]
                }
                if opp.exchange_long in occupied or opp.exchange_short in occupied:
                    continue  # 该交易所已在另一个交易对中持仓
                if best is None or opp.score > best.score:
                    best = opp
                    break

        if best is None:
            logger.debug("未发现可用套利机会（所有可用交易所对均已满仓或无满足条件的机会）")
            return

        pair_key_str = _pair_key(best.exchange_long, best.exchange_short)
        n_existing = len(self._active_trades.get(pair_key_str, []))

        logger.info(
            f"发现机会: [{best.strategy}] {best.symbol} "
            f"{best.exchange_long}↔{best.exchange_short} "
            f"预期收益={best.expected_profit_pct:.3%} "
            f"槽位={n_existing+1}/{settings.max_positions_per_pair}"
        )

        # 梯度仓位：按 gradient_size_ratios 权重分配 position_size_pct 总量
        _slot_weights = _parse_gradient_ratios(settings.gradient_size_ratios)
        _slot_w = _slot_weights[n_existing] if n_existing < len(_slot_weights) else _slot_weights[-1]
        per_slot_pct = settings.position_size_pct * _slot_w
        price = best.price_long
        size, balance_info = await risk_manager.compute_position_size(
            best.exchange_long, best.exchange_short, price,
            size_pct_override=per_slot_pct,
        )
        if size <= 0:
            logger.warning(f"[开仓取消] 仓位计算为 0：{balance_info}")
            return

        # 价格合理性：两所报价差异超 30% 说明是不同代币共用了同名 symbol，直接拒绝
        price_ratio = max(best.price_long, best.price_short) / min(best.price_long, best.price_short)
        if price_ratio > 1.30:
            logger.warning(
                f"[开仓拒绝] {best.symbol} 两所价格差异 {(price_ratio - 1) * 100:.1f}%"
                f"（{best.exchange_long}={best.price_long:.6f} / "
                f"{best.exchange_short}={best.price_short:.6f}），疑似同名异币"
            )
            return

        # 实时确认 4 路报价均新鲜
        ask_long  = market_data.get_ask(best.exchange_long,  best.symbol)
        bid_long  = market_data.get_bid(best.exchange_long,  best.symbol)
        ask_short = market_data.get_ask(best.exchange_short, best.symbol)
        bid_short = market_data.get_bid(best.exchange_short, best.symbol)
        current_ask, current_bid = ask_long, bid_short
        if not all([ask_long, bid_long, ask_short, bid_short]):
            logger.debug(
                f"[开仓取消] {best.symbol} 行情不完整 "
                f"({best.exchange_long}: ask={ask_long} bid={bid_long}  "
                f"{best.exchange_short}: ask={ask_short} bid={bid_short})"
            )
            return

        current_spread_pct = (current_bid - current_ask) / min(current_bid, current_ask) * 100

        # 计算本槽开仓所需阈值
        thr = spread_stats.get_thresholds(best.symbol, best.exchange_long, best.exchange_short)
        _raw_thr = thr[0] if thr else (settings.min_spread_pct * 100)
        min_thr  = max(_raw_thr, ROUND_TRIP_FEE_PCT)   # 基础阈值

        if n_existing == 0:
            required_spread = min_thr
        else:
            # 第 n_existing 笔加仓，需要额外 n × ADD_Z × σ
            sigma = spread_stats.get_sigma(best.symbol, best.exchange_long, best.exchange_short)
            if sigma and sigma > 0:
                required_spread = min_thr + n_existing * settings.add_position_z_step * sigma
            else:
                # 无 σ 时退化为固定步长（25% open_thr 每槽）
                required_spread = min_thr * (1.0 + n_existing * 0.25)

        if current_spread_pct < required_spread:
            if n_existing == 0:
                logger.info(
                    f"[开仓取消] {best.symbol} 价差已消失 "
                    f"{current_spread_pct:.3f}% < {required_spread:.4f}%"
                )
            else:
                logger.info(
                    f"[加仓取消] {best.symbol} 第{n_existing+1}笔 "
                    f"价差 {current_spread_pct:.3f}% < 加仓阈值 {required_spread:.4f}%"
                )
            return

        # 梯度加仓：当前价差必须严格高于所有已有槽位的入场价差
        # 防止价差收窄过程中反复触发加仓阈值
        if n_existing > 0:
            existing_slots = self._active_trades.get(pair_key_str, [])
            max_entry_spread = max(
                (t["entry_price_short"] - t["entry_price_long"]) / t["entry_price_long"] * 100
                for t in existing_slots
            )
            if current_spread_pct <= max_entry_spread:
                logger.info(
                    f"[加仓取消] {best.symbol} 第{n_existing+1}笔 "
                    f"当前价差 {current_spread_pct:.3f}% ≤ 已有最高入场价差 {max_entry_spread:.3f}%，"
                    f"价差未继续扩大，拒绝加仓"
                )
                return

        spread_pct = abs(best.price_short - best.price_long) / min(best.price_short, best.price_long)
        long_result, short_result = await self._executor.open_arbitrage(
            best.exchange_long, best.exchange_short, best.symbol, size, spread_pct
        )

        if not long_result.success or not short_result.success:
            logger.warning(f"开仓失败 long={long_result.error} short={short_result.error}")
            return

        long_filled  = long_result.filled  if long_result.filled  and long_result.filled  > 0 else None
        short_filled = short_result.filled if short_result.filled and short_result.filled > 0 else None
        if long_filled is None or short_filled is None:
            logger.warning(
                f"[开仓取消] {best.symbol} 一腿 0 成交 "
                f"(long={long_result.filled}, short={short_result.filled})，紧急平掉已成交腿"
            )
            if long_filled:
                await self._executor.close_arbitrage(
                    best.exchange_long, best.exchange_short, best.symbol, long_filled, 0.0
                )
            elif short_filled:
                await self._executor.close_arbitrage(
                    best.exchange_long, best.exchange_short, best.symbol, short_filled, 0.0
                )
            return

        trade = await self._save_trade_open(best, size, long_result, short_result, slot_index=n_existing)
        self._active_trades.setdefault(pair_key_str, []).append(trade)
        self._refresh_status()

        if self._notify_fn:
            rebalance_warn = ""
            if balance_info.get("needs_rebalance"):
                rebalance_warn = (
                    f"\n⚠️ 余额失衡 {balance_info['imbalance_pct']:.1f}%"
                    f"（{balance_info['ex_long']}=${balance_info['bal_long']:.0f} / "
                    f"{balance_info['ex_short']}=${balance_info['bal_short']:.0f}）"
                    f"，建议补充资金"
                )
            slot_tag = f" [槽{n_existing+1}/{settings.max_positions_per_pair}]" if n_existing > 0 else ""
            await self._notify_fn(
                f"✅ 开仓 #{trade['id']}{slot_tag}\n{best.symbol}\n"
                f"多: {best.exchange_long} @ {long_result.avg_price:.4f}\n"
                f"空: {best.exchange_short} @ {short_result.avg_price:.4f}\n"
                f"数量: {size:.6f}  名义=${balance_info.get('notional_usd', 0):.2f}"
                f"{rebalance_warn}"
            )

    # ── 监控所有活跃仓位 ──────────────────────────────────────────
    async def _monitor_all(self):
        for key in list(self._active_trades.keys()):
            for trade in list(self._active_trades.get(key, [])):
                closed = await self._check_and_close_one(trade)
                if closed:
                    self._active_trades[key] = [
                        t for t in self._active_trades.get(key, [])
                        if t["id"] != trade["id"]
                    ]
            if not self._active_trades.get(key):
                self._active_trades.pop(key, None)
        self._refresh_status()

    async def _check_and_close_one(self, trade: dict) -> bool:
        """检查单笔仓位是否应平仓，执行平仓后返回 True"""
        symbol   = trade["symbol"]
        ex_long  = trade["exchange_long"]
        ex_short = trade["exchange_short"]

        current_long  = market_data.get_bid(ex_long,  symbol)
        current_short = market_data.get_ask(ex_short, symbol)
        if not current_long or not current_short:
            # 记录行情首次缺失时间；超过 10 分钟仍无行情则强制平仓
            if "market_data_missing_since" not in trade:
                trade["market_data_missing_since"] = datetime.utcnow()
                logger.warning(f"[行情缺失] #{trade['id']} {symbol} 行情暂缺，开始计时")
            else:
                missing_mins = (datetime.utcnow() - trade["market_data_missing_since"]).total_seconds() / 60
                if missing_mins >= 10:
                    logger.warning(
                        f"[行情缺失] #{trade['id']} {symbol} 行情持续缺失 {missing_mins:.1f} 分钟，强制平仓"
                    )
                    lr, sr = await self._executor.close_arbitrage(
                        ex_long, ex_short, symbol, trade["position_size"], 0.0
                    )
                    try:
                        await self._save_trade_close(trade, lr, sr, 0.0, f"行情缺失超时 {missing_mins:.0f}min")
                    except Exception as e:
                        logger.error(f"[行情缺失平仓] #{trade['id']} 保存失败: {e}")
                    if self._notify_fn:
                        await self._notify_fn(
                            f"⚠️ 行情缺失强制平仓 #{trade['id']}\n{symbol}\n"
                            f"行情持续缺失 {missing_mins:.0f} 分钟，已自动平仓"
                        )
                    return True
            return False
        # 行情恢复，清除缺失计时
        trade.pop("market_data_missing_since", None)

        should_stop, pnl_pct = risk_manager.check_loss(
            trade["entry_price_long"], trade["entry_price_short"],
            current_long, current_short, trade["position_size"],
        )

        strategy = self._strategies.get(trade["strategy"])
        should_close, reason = False, ""
        if strategy:
            should_close, reason = await strategy.should_close(trade)

        if should_stop:
            reason = f"止损触发 ({pnl_pct:.2%})"
            should_close = True

        opened_at = trade.get("opened_at")
        if opened_at and not should_close:
            hold_hours = (datetime.utcnow() - opened_at).total_seconds() / 3600
            if hold_hours >= settings.max_hold_hours:
                reason = f"持仓超时 {hold_hours:.1f}h ≥ {settings.max_hold_hours}h"
                should_close = True

        if not should_close:
            return False

        spread_pct = abs(current_short - current_long) / min(current_short, current_long)
        lr, sr = await self._executor.close_arbitrage(
            ex_long, ex_short, symbol, trade["position_size"], spread_pct
        )
        try:
            await self._save_trade_close(trade, lr, sr, pnl_pct, reason)
        except Exception as e:
            logger.error(f"[监控平仓] #{trade['id']} 保存失败（仓位仍会从内存移除）: {e}")

        if self._notify_fn:
            await self._notify_fn(
                f"{'🛑' if should_stop else '✅'} 平仓 #{trade['id']}\n"
                f"{symbol} | {reason}\n"
                f"盈亏: {pnl_pct:.2%}"
            )
        return True

    # ── 数据库写入 ────────────────────────────────────────────────
    async def _save_trade_open(
        self, opp: Opportunity, size: float, lr, sr, slot_index: int = 0
    ) -> dict:
        actual_size = min(lr.filled, sr.filled)
        async with AsyncSessionLocal() as db:
            trade = ArbitrageTrade(
                strategy=opp.strategy,
                symbol=opp.symbol,
                exchange_long=opp.exchange_long,
                exchange_short=opp.exchange_short,
                entry_price_long=lr.avg_price,
                entry_price_short=sr.avg_price,
                position_size=actual_size,
                notional_value=lr.avg_price * actual_size,
                fee_usd=lr.fee_usd + sr.fee_usd,
                status=ArbitrageStatus.ACTIVE,
                is_paper=settings.paper_mode,
            )
            db.add(trade)
            await db.flush()

            for leg, result, side in [
                ("long",  lr, OrderSide.LONG),
                ("short", sr, OrderSide.SHORT),
            ]:
                db.add(Order(
                    trade_id=trade.id,
                    exchange=opp.exchange_long if leg == "long" else opp.exchange_short,
                    symbol=opp.symbol,
                    side=side,
                    order_type="market",
                    price=result.avg_price,
                    amount=size,
                    filled_amount=result.filled,
                    avg_fill_price=result.avg_price,
                    fee_usd=result.fee_usd,
                    exchange_order_id=result.order_id,
                    status=OrderStatus.FILLED,
                    leg=leg,
                    phase="open",
                ))

            opened_at = datetime.utcnow()
            notional_long  = lr.avg_price * actual_size
            notional_short = sr.avg_price * actual_size
            await db.commit()
            return {
                "id":                  trade.id,
                "strategy":            opp.strategy.value,
                "symbol":              opp.symbol,
                "exchange_long":       opp.exchange_long,
                "exchange_short":      opp.exchange_short,
                "entry_price_long":    lr.avg_price,
                "entry_price_short":   sr.avg_price,
                "position_size":       actual_size,
                "notional_value":      notional_long,
                "notional_value_short": notional_short,
                "opened_at":           opened_at,
                "expected_profit_pct": opp.expected_profit_pct,
                "is_paper":            settings.paper_mode,
                "slot_index":          slot_index,
            }

    async def _save_trade_close(self, trade: dict, lr, sr, pnl_pct: float, reason: str):
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(ArbitrageTrade).where(ArbitrageTrade.id == trade["id"])
            )
            row = result.scalar_one_or_none()
            if row:
                row.exit_price_long  = lr.avg_price if lr.success else None
                row.exit_price_short = sr.avg_price if sr.success else None
                if lr.success and lr.avg_price and sr.success and sr.avg_price:
                    _, pnl_pct = risk_manager.check_loss(
                        trade["entry_price_long"], trade["entry_price_short"],
                        lr.avg_price, sr.avg_price, trade["position_size"],
                    )
                size = trade["position_size"]
                pnl_long_usd  = ((lr.avg_price or 0) - trade["entry_price_long"])  * size if (lr.success and lr.avg_price) else 0.0
                pnl_short_usd = (trade["entry_price_short"] - (sr.avg_price or 0)) * size if (sr.success and sr.avg_price) else 0.0
                row.pnl_pct   = pnl_pct
                row.pnl_usd   = pnl_long_usd + pnl_short_usd
                row.fee_usd   = (row.fee_usd or 0) + lr.fee_usd + sr.fee_usd
                row.status    = ArbitrageStatus.CLOSED
                row.stop_reason = reason
                row.closed_at = datetime.utcnow()

                for leg, result, side in [
                    ("long",  lr, OrderSide.LONG),
                    ("short", sr, OrderSide.SHORT),
                ]:
                    if result.success and result.avg_price:
                        db.add(Order(
                            trade_id=trade["id"],
                            exchange=trade["exchange_long"] if leg == "long" else trade["exchange_short"],
                            symbol=trade["symbol"],
                            side=side,
                            order_type="market",
                            price=result.avg_price,
                            amount=trade["position_size"],
                            filled_amount=trade["position_size"],
                            avg_fill_price=result.avg_price,
                            fee_usd=result.fee_usd,
                            exchange_order_id=result.order_id,
                            status=OrderStatus.FILLED,
                            leg=leg,
                            phase="close",
                        ))

                await db.commit()

                if settings.paper_mode and trade.get("notional_value"):
                    notional_l = trade["notional_value"]
                    notional_s = trade.get("notional_value_short", notional_l)
                    try:
                        paper_balance.release(trade["exchange_long"],  notional_l, pnl_long_usd,  lr.fee_usd)
                        paper_balance.release(trade["exchange_short"], notional_s, pnl_short_usd, sr.fee_usd)
                    except Exception as e:
                        logger.error(f"[虚拟余额] #{trade['id']} 释放失败（不影响平仓）: {e}")


runner = StrategyRunner()
