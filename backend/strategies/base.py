from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from backend.database.models import StrategyType


@dataclass
class Opportunity:
    """套利机会描述"""
    strategy: StrategyType
    symbol: str
    exchange_long: str
    exchange_short: str
    expected_profit_pct: float      # 预期收益率
    price_long: float               # 多腿入场价（Ask）
    price_short: float              # 空腿入场价（Bid）
    score: float = 0.0              # 综合评分（用于选择最优机会）
    found_at: datetime = field(default_factory=datetime.utcnow)


class BaseStrategy(ABC):
    name: StrategyType

    @abstractmethod
    async def scan(self, symbols: list[str]) -> list[Opportunity]:
        """扫描所有公共合约，返回套利机会列表（按 score 降序）"""
        ...

    @abstractmethod
    async def should_close(self, trade: dict) -> tuple[bool, str]:
        """
        判断是否应该平仓。
        返回 (是否平仓, 原因)
        """
        ...
