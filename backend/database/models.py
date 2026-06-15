from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, Enum, Text, UniqueConstraint
# Note: StrategyType.SPREAD is kept for reference; strategy column uses String for DB compatibility
from sqlalchemy.orm import declarative_base
from datetime import datetime
import enum

Base = declarative_base()


class StrategyType(str, enum.Enum):
    SPREAD = "spread"


class OrderSide(str, enum.Enum):
    LONG = "long"
    SHORT = "short"


class OrderStatus(str, enum.Enum):
    PENDING = "pending"
    OPEN = "open"
    FILLED = "filled"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ArbitrageStatus(str, enum.Enum):
    SCANNING = "scanning"
    OPENING = "opening"
    ACTIVE = "active"
    CLOSING = "closing"
    CLOSED = "closed"
    STOPPED = "stopped"


class ArbitrageTrade(Base):
    """一次完整的套利交易（包含两腿）"""
    __tablename__ = "arbitrage_trades"

    id = Column(Integer, primary_key=True, index=True)
    strategy = Column(String(30), nullable=False)
    symbol = Column(String(30), nullable=False)          # e.g. BTC/USDT:USDT
    exchange_long = Column(String(20), nullable=False)
    exchange_short = Column(String(20), nullable=False)
    entry_price_long = Column(Float)
    entry_price_short = Column(Float)
    exit_price_long = Column(Float)
    exit_price_short = Column(Float)
    position_size = Column(Float)                        # 两腿等量
    notional_value = Column(Float)                       # 名义价值 USD
    pnl_usd = Column(Float, default=0.0)
    pnl_pct = Column(Float, default=0.0)
    fee_usd = Column(Float, default=0.0)
    is_paper = Column(Boolean, default=False)             # 是否为模拟盘交易
    status = Column(Enum(ArbitrageStatus), default=ArbitrageStatus.SCANNING)
    stop_reason = Column(String(100))                    # 止损原因
    opened_at = Column(DateTime, default=datetime.utcnow)
    closed_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class Order(Base):
    """单腿订单记录"""
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    trade_id = Column(Integer, index=True)
    exchange = Column(String(20), nullable=False)
    symbol = Column(String(30), nullable=False)
    side = Column(Enum(OrderSide), nullable=False)
    order_type = Column(String(10))                      # limit / market
    price = Column(Float)
    amount = Column(Float)
    filled_amount = Column(Float, default=0.0)
    avg_fill_price = Column(Float)
    fee_usd = Column(Float, default=0.0)
    exchange_order_id = Column(String(100))
    status = Column(Enum(OrderStatus), default=OrderStatus.PENDING)
    leg = Column(String(10))                             # "long" or "short"
    phase = Column(String(10), default="open")           # "open" or "close"
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ExchangeBalance(Base):
    """交易所账户余额快照"""
    __tablename__ = "exchange_balances"

    id = Column(Integer, primary_key=True, index=True)
    exchange = Column(String(20), nullable=False)
    total_usd = Column(Float, default=0.0)
    available_usd = Column(Float, default=0.0)
    margin_used_usd = Column(Float, default=0.0)
    recorded_at = Column(DateTime, default=datetime.utcnow)


class SystemLog(Base):
    """系统事件日志"""
    __tablename__ = "system_logs"

    id = Column(Integer, primary_key=True, index=True)
    level = Column(String(10))                           # INFO / WARN / ERROR
    module = Column(String(50))
    message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class PriceSnapshot(Base):
    """
    每 15 分钟记录各交易所每个币种的价格快照，保留 7 天。
    每所每币独立一行，查询时按时间桶对齐两所数据来计算价差分布。
    后续加入新交易所或做任意所间分析无需改表结构。
    """
    __tablename__ = "price_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    exchange = Column(String(20), nullable=False, index=True)
    symbol = Column(String(30), nullable=False, index=True)
    bid = Column(Float)
    ask = Column(Float)
    mid = Column(Float)                  # (bid + ask) / 2
    recorded_at = Column(DateTime, nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("exchange", "symbol", "recorded_at", name="uq_price_snapshot"),
    )


class OhlcvHistory(Base):
    """
    从交易所 API 下载的历史 K 线数据。
    与 price_snapshots（实时采集）完全独立：来源不同、字段不同、增量方式不同。
    price_snapshots 由后台每 15 分钟写入；
    OhlcvHistory 由 history_backfill 一次性/按需拉取，不互相覆盖。
    """
    __tablename__ = "ohlcv_history"

    id         = Column(Integer, primary_key=True, index=True)
    exchange   = Column(String(20), nullable=False, index=True)
    symbol     = Column(String(30), nullable=False, index=True)
    timeframe  = Column(String(5),  nullable=False, index=True)   # "1h" / "4h" 等
    ts         = Column(DateTime,   nullable=False, index=True)   # K 线开盘时间（UTC）
    open_price = Column(Float)
    high_price = Column(Float)
    low_price  = Column(Float)
    close_price= Column(Float)
    volume     = Column(Float)

    __table_args__ = (
        UniqueConstraint("exchange", "symbol", "timeframe", "ts", name="uq_ohlcv_history"),
    )


class SystemSetting(Base):
    """持久化系统开关，key-value 格式，重启后保留"""
    __tablename__ = "system_settings"

    key = Column(String(100), primary_key=True)
    value = Column(String(500), default="")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ApiKeyRecord(Base):
    """
    前端录入的 API Key，存于本地 SQLite。
    优先级高于 .env 文件。
    secret 字段存明文（仅本地使用，不上传不共享）。
    """
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    exchange = Column(String(20), unique=True, nullable=False, index=True)
    api_key = Column(String(300), default="")
    api_secret = Column(String(300), default="")
    passphrase = Column(String(200), default="")    # OKX / Bitget / KuCoin 需要
    is_testnet_key = Column(Boolean, default=True)  # 该 Key 是否为测试网专用
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
