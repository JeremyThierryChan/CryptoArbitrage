"""
模拟盘虚拟余额管理器。

每个交易所维护两个账本：
  available  — 可用于开新仓的余额
  reserved   — 已被当前持仓占用的名义价值（保证金）

开仓时：available -= notional + fee；reserved += notional
平仓时：reserved -= notional；available += notional + pnl - fee
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class PaperBalance:

    def __init__(self):
        self._available: dict[str, float] = {}
        self._reserved:  dict[str, float] = {}
        self._initial_usd: float = 10_000.0

    # ── 初始化 / 重置 ─────────────────────────────────────────────

    def initialize(self, exchanges: list[str], initial_usd: float):
        self._initial_usd = initial_usd
        for ex in exchanges:
            if ex not in self._available:
                self._available[ex] = initial_usd
                self._reserved[ex]  = 0.0
        logger.info(
            f"[模拟盘] 虚拟余额初始化：{exchanges}，每所 ${initial_usd:,.0f}"
        )

    def reset(self, exchanges: list[str], initial_usd: Optional[float] = None):
        if initial_usd is not None:
            self._initial_usd = initial_usd
        for ex in exchanges:
            self._available[ex] = self._initial_usd
            self._reserved[ex]  = 0.0
        logger.info(f"[模拟盘] 虚拟余额已重置：每所 ${self._initial_usd:,.0f}")

    # ── 查询 ─────────────────────────────────────────────────────

    def get_available(self, exchange: str) -> float:
        return self._available.get(exchange, self._initial_usd)

    def get_total(self, exchange: str) -> float:
        return (
            self._available.get(exchange, self._initial_usd)
            + self._reserved.get(exchange, 0.0)
        )

    def snapshot(self) -> dict:
        """返回所有交易所的余额快照（供 API 使用）"""
        exchanges = set(self._available) | set(self._reserved)
        return {
            ex: {
                "available": round(self._available.get(ex, 0.0), 4),
                "reserved":  round(self._reserved.get(ex, 0.0),  4),
                "total":     round(self.get_total(ex),            4),
            }
            for ex in exchanges
        }

    # ── 开仓 / 平仓 ───────────────────────────────────────────────

    def reserve(self, exchange: str, notional: float, fee: float):
        """开仓：锁定名义价值 + 扣除手续费"""
        cost = notional + fee
        self._available[exchange] = self._available.get(exchange, self._initial_usd) - cost
        self._reserved[exchange]  = self._reserved.get(exchange,  0.0) + notional
        logger.debug(
            f"[模拟盘] {exchange} 开仓锁定 ${notional:.2f} 手续费 ${fee:.2f}"
            f" → 可用 ${self._available[exchange]:.2f}"
        )

    def rebalance(self, imbalance_threshold: float) -> dict:
        """
        将各交易所总余额（available + reserved）均摊到平均值。
        仅调整 available，reserved 不动。
        imbalance_threshold: 0.05 = 5%，差异不足时跳过。
        返回 {"rebalanced": bool, "before": {...}, "after": {...}}
        """
        exchanges = list(self._available.keys())
        if len(exchanges) < 2:
            return {"rebalanced": False, "reason": "交易所数量不足"}

        totals = {ex: self.get_total(ex) for ex in exchanges}
        avg = sum(totals.values()) / len(exchanges)
        if avg <= 0:
            return {"rebalanced": False, "reason": "余额为零"}

        max_total = max(totals.values())
        min_total = min(totals.values())
        imbalance = (max_total - min_total) / avg

        if imbalance < imbalance_threshold:
            return {
                "rebalanced": False,
                "reason": f"失衡率 {imbalance:.1%} 小于阈值 {imbalance_threshold:.1%}，无需均衡",
            }

        before = self.snapshot()
        for ex in exchanges:
            reserved = self._reserved.get(ex, 0.0)
            self._available[ex] = max(0.0, avg - reserved)

        logger.info(
            f"[模拟盘] 虚拟余额均衡：avg=${avg:.2f}，"
            f"失衡率 {imbalance:.1%} → 已重新分配"
        )
        return {"rebalanced": True, "before": before, "after": self.snapshot()}

    def release(self, exchange: str, notional: float, pnl_usd: float, fee: float):
        """平仓：释放保证金，结算 P&L，扣除手续费"""
        reserved = self._reserved.get(exchange, 0.0)
        release_amt = min(notional, reserved)
        self._reserved[exchange]  = max(0.0, reserved - release_amt)
        self._available[exchange] = self._available.get(exchange, 0.0) + release_amt + pnl_usd - fee
        logger.debug(
            f"[模拟盘] {exchange} 平仓释放 ${release_amt:.2f}"
            f" P&L ${pnl_usd:+.2f} 手续费 ${fee:.2f}"
            f" → 可用 ${self._available[exchange]:.2f}"
        )


paper_balance = PaperBalance()
