import logging
from typing import Optional
from backend.config.settings import settings
from backend.core.exchange_manager import exchange_manager

logger = logging.getLogger(__name__)


class RiskManager:
    """
    风险控制：
    1. 单笔套利亏损超 max_loss_pct → 触发平仓信号
    2. 两所余额差异超 balance_imbalance_threshold → 警告，需手动补平
    3. 开仓尺寸 = min(两所余额) × position_size_pct（百分比基准）
       - 差异 < 5%：视为相等，取最小值（避免无谓转账）
       - 差异 ≥ 5%：警告，仍以最小余额为基准保证两腿等量
    """

    def check_loss(
        self,
        entry_price_long: float,
        entry_price_short: float,
        current_price_long: float,
        current_price_short: float,
        position_size: float,
    ) -> tuple[bool, float]:
        # 任一实时价格为 0 或 None 说明行情数据缺失，返回安全默认值（不触发止损）
        if not current_price_long or not current_price_short:
            return False, 0.0
        pnl_long  = (current_price_long  - entry_price_long)  * position_size
        pnl_short = (entry_price_short   - current_price_short) * position_size
        total_pnl = pnl_long + pnl_short
        # 套利仓位两腿均占用资金，分母用两腿合计名义价值，使 pnl_pct 反映实际资金回报率
        notional  = (entry_price_long + entry_price_short) * position_size
        if notional <= 0:
            return False, 0.0
        pnl_pct    = total_pnl / notional
        should_stop = pnl_pct <= -settings.max_loss_pct
        return should_stop, pnl_pct

    async def compute_position_size(
        self,
        ex_long: str,
        ex_short: str,
        price: float,
        size_pct_override: Optional[float] = None,
    ) -> tuple[float, dict]:
        """
        根据两所余额动态计算开仓数量。

        返回：
          size        — 合约数量（两腿等量）
          balance_info — 详细余额及警告信息，供日志/通知使用
        """
        if price <= 0:
            return 0.0, {}

        if settings.paper_mode:
            from backend.core.paper_balance import paper_balance
            bal_long  = paper_balance.get_available(ex_long)
            bal_short = paper_balance.get_available(ex_short)
        else:
            bal_long  = await self._get_balance(ex_long)
            bal_short = await self._get_balance(ex_short)

        if bal_long is None or bal_short is None:
            logger.warning(f"[仓位计算] 无法获取余额：{ex_long}={bal_long} {ex_short}={bal_short}")
            return 0.0, {"error": "余额获取失败"}

        max_bal   = max(bal_long, bal_short)
        min_bal   = min(bal_long, bal_short)
        imbalance = (max_bal - min_bal) / max_bal if max_bal > 0 else 0.0

        threshold = settings.balance_imbalance_threshold  # 默认 0.05

        if imbalance < threshold:
            # 差异 < 5%，视为相等，以最小值为基准（避免过度开仓）
            baseline_usd = min_bal
            needs_rebalance = False
        else:
            # 差异 ≥ 5%，以最小余额为基准，两腿等量，但发出警告
            baseline_usd = min_bal
            needs_rebalance = True
            baseline_ex  = ex_long if bal_long < bal_short else ex_short
            rich_ex      = ex_short if bal_long < bal_short else ex_long
            logger.warning(
                f"[仓位计算] 余额失衡 {imbalance:.1%}（{ex_long}=${bal_long:.0f} / "
                f"{ex_short}=${bal_short:.0f}），"
                f"建议从 {rich_ex} 向 {baseline_ex} 补充资金"
            )

        effective_pct = size_pct_override if size_pct_override is not None else settings.position_size_pct
        notional_usd = baseline_usd * effective_pct

        # max_notional_usd 绝对上限（0 = 不限）
        capped = False
        if settings.max_notional_usd > 0 and notional_usd > settings.max_notional_usd:
            notional_usd = settings.max_notional_usd
            capped = True

        size = notional_usd / price

        balance_info = {
            "ex_long":          ex_long,
            "ex_short":         ex_short,
            "bal_long":         round(bal_long,  2),
            "bal_short":        round(bal_short, 2),
            "baseline_usd":     round(baseline_usd, 2),
            "position_size_pct": effective_pct,
            "notional_usd":     round(notional_usd, 2),
            "size":             size,
            "imbalance_pct":    round(imbalance * 100, 2),
            "needs_rebalance":  needs_rebalance,
            "capped_by_max_notional": capped,
        }

        logger.info(
            f"[仓位计算] {ex_long}↔{ex_short} "
            f"余额差异={imbalance:.1%} 基准=${baseline_usd:.0f} "
            f"× {effective_pct:.0%} = ${notional_usd:.2f} "
            f"→ {size:.6f} 张"
        )
        return size, balance_info

    async def check_fund_imbalance(self) -> Optional[dict]:
        """检查全部活跃交易所的资金失衡情况（供 WebSocket / 仪表盘使用）"""
        active = exchange_manager.active_exchanges()
        if len(active) < 2:
            return None

        balances = {}
        if settings.paper_mode:
            # 模拟盘：使用虚拟余额，不查询真实/测试网账户
            from backend.core.paper_balance import paper_balance
            for ex_name in active:
                balances[ex_name] = paper_balance.get_total(ex_name)
        else:
            for ex_name in active:
                b = await exchange_manager.fetch_balance(ex_name)
                if b:
                    balances[ex_name] = b.get("total", 0.0)

        if len(balances) < 2:
            return None

        values  = list(balances.values())
        max_val = max(values)
        min_val = min(values)
        if max_val <= 0:
            return None

        imbalance = (max_val - min_val) / max_val
        if imbalance >= settings.fund_imbalance_threshold:
            rich = max(balances, key=balances.get)
            poor = min(balances, key=balances.get)
            return {
                "imbalance_pct":   round(imbalance * 100, 2),
                "rich_exchange":   rich,
                "rich_amount":     round(balances[rich], 2),
                "poor_exchange":   poor,
                "poor_amount":     round(balances[poor], 2),
                "threshold_pct":   settings.fund_imbalance_threshold * 100,
            }
        return None

    async def _get_balance(self, ex_name: str) -> Optional[float]:
        b = await exchange_manager.fetch_balance(ex_name)
        if b:
            return b.get("total", 0.0)
        return None

    # 保留旧接口，供回测引擎（不依赖真实余额）使用
    def size_from_budget(self, budget_usd: float, price: float, leverage: int = 1) -> float:
        if price <= 0:
            return 0.0
        return (budget_usd * leverage) / price


risk_manager = RiskManager()
