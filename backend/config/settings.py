from pydantic_settings import BaseSettings
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False

    # Database
    database_url: str = f"sqlite+aiosqlite:///{BASE_DIR}/data/arbitrage.db"

    # AI 分析
    anthropic_api_key: str = ""          # Anthropic Claude API Key，用于价差异常分析

    # Telegram
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Bark
    bark_device_key: str = ""
    bark_server_url: str = "https://api.day.app"

    # Risk Management
    max_loss_pct: float = 0.10               # 单笔最大亏损 10%
    fund_imbalance_threshold: float = 0.20   # 账户资金偏差超 20% 触发平衡提醒
    min_spread_pct: float = 0.003            # 最小价差阈值 0.3%

    # Position Sizing（百分比开仓）
    position_size_pct: float = 0.30          # 梯度四槽合计占基准余额的比例（默认 30%）
    balance_imbalance_threshold: float = 0.05  # 两所余额差异 < 5% 视为相等，不以最小为基准

    # Execution
    maker_spread_threshold: float = 0.002  # 价差 < 0.2% 用 Maker，否则 Taker
    order_timeout_seconds: int = 30
    slippage_tolerance: float = 0.001

    # 历史 K 线数据目录（容器内路径，通过 docker-compose 挂载到 NAS 或本地目录）
    historical_data_dir: str = "/app/data/historical"

    # Scanner
    min_volume_usd: float = 1_000_000   # 最小 24h 交易量 (USD)；测试网/无数据时自动跳过
    max_monitored_symbols: int = 0      # 监控品种上限，0 = 不限（由成交量过滤器决定）
    scan_interval_seconds: int = 180    # 合约扫描循环间隔（含每所一次 fetch_tickers，越长越省流量）

    # 行情服务（省流量关键项）
    # WS 交易所走 WebSocket 推送（高效）；不支持 WS 或降级的交易所走 REST 轮询。
    # rest_poll_interval 控制 REST 轮询频率：每次 fetch_tickers 拉取该所全部品种，
    # 频率越低越省流量。套利价差持续时间远长于秒级，3s 足够，无需 0.5s 高频。
    rest_poll_interval: float = 3.0

    # Strategy runner
    strategy_check_interval: int = 10  # 秒，策略轮询间隔

    # 最大持仓时间（小时），超时强制平仓
    max_hold_hours: float = 24.0

    # 单笔最大名义价值（USD），0 = 不限；与 position_size_pct 同时生效，取较小值
    max_notional_usd: float = 0.0

    # ── 全局交易模式 ──────────────────────────────────────────────
    # "paper"   模拟盘：不下真实订单，使用虚拟余额，行情来自主网（真实行情）
    # "testnet" 测试网：在交易所测试网/Demo 端点下真实测试单，不动真实资金
    # "live"    实盘：在主网下真实订单，动用真实资金（需 live_trading_armed=True 才会真正下单）
    trading_mode: str = "paper"
    # 实盘下单总开关（安全闸）。仅当 trading_mode="live" 且此项为 True 时才会真正下真实单。
    live_trading_armed: bool = False

    # 模拟盘模式：True = 不下真实订单，使用虚拟余额（由 trading_mode 派生，保留以兼容旧逻辑）
    paper_mode: bool = False
    paper_initial_balance_usd: float = 10_000.0

    # 跨所价差平仓模式
    # "conservative"：价差回归到开仓侧平仓线即平（μ+0.5σ），低风险低收益
    # "aggressive"   ：价差穿越均值到达对侧平仓线才平（μ-0.5σ），高收益但持仓更久
    spread_close_mode: str = "conservative"

    # 梯度开仓：同一交易所对允许的最大并发仓位数
    # 第 n 笔要求价差 ≥ open_thr + (n-1) × add_position_z_step × σ
    max_positions_per_pair: int = 4
    add_position_z_step: float = 0.5
    # 梯度仓位比例权重（逗号分隔整数），归一化后乘以 position_size_pct；默认 1:2:4:8
    gradient_size_ratios: str = "1,2,4,8"

    class Config:
        env_file = str(BASE_DIR / ".env")
        env_file_encoding = "utf-8"


settings = Settings()
