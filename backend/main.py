import asyncio
import logging
import sys
from pathlib import Path

# 确保项目根目录在 Python 路径中
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from backend.config.settings import settings as app_settings
from backend.database.db import init_db, AsyncSessionLocal
from backend.database.models import SystemSetting
from sqlalchemy import select
from backend.core.exchange_manager import exchange_manager
from backend.core.scanner import scanner
from backend.core.market_data import market_data
from backend.strategies.runner import runner
from backend.notifications.notifier import notify
from backend.notifications.telegram_bot import telegram as _telegram_notifier
from backend.api.routes import exchanges, strategies, positions, orders, backtest, settings as settings_router, opportunities as opportunities_router, market_data as market_data_router
from backend.core.paper_balance import paper_balance
from backend.core.spread_stats import spread_stats
from backend.api.websocket import ws_endpoint, realtime_snapshot_loop
from backend.core.risk_manager import risk_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(
            Path(__file__).resolve().parent.parent / "logs" / "arbitrage.log",
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("=== CryptoArbitrage 启动 ===")

    # 初始化数据库
    await init_db()
    logger.info("数据库初始化完成")

    # 连接交易所
    await exchange_manager.connect_all()

    # 恢复持久化的系统设置（real_market_data_mode 由 paper_mode 接管，此处仅做兼容保留）
    pass

    # 恢复交易所启用/禁用状态（覆盖 yaml 默认值）
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(SystemSetting).where(SystemSetting.key.like("exchange_enabled_%"))
        )
        for s in result.scalars().all():
            ex_name = s.key[len("exchange_enabled_"):]
            if s.value == "0":
                # yaml 默认 enabled=True 的交易所被用户手动禁用过
                await exchange_manager.disable_exchange(ex_name)
                logger.info(f"恢复设置：{ex_name} → 已禁用")
            elif s.value == "1" and ex_name not in exchange_manager._exchanges:
                # yaml 默认 enabled=False 的交易所被用户手动启用过
                ok = await exchange_manager.enable_exchange(ex_name)
                logger.info(f"恢复设置：{ex_name} → {'已连接' if ok else '连接失败'}")

    # 恢复策略参数（开仓比例、失衡阈值、平仓模式、最大名义价值、模拟盘）
    _strategy_setting_keys = {
        "position_size_pct":           lambda v: setattr(app_settings, "position_size_pct",           float(v)),
        "balance_imbalance_threshold": lambda v: setattr(app_settings, "balance_imbalance_threshold", float(v)),
        "spread_close_mode":           lambda v: setattr(app_settings, "spread_close_mode",           v),
        "max_notional_usd":            lambda v: setattr(app_settings, "max_notional_usd",            float(v)),
        "min_spread_pct":              lambda v: setattr(app_settings, "min_spread_pct",              float(v)),
        "max_loss_pct":                lambda v: setattr(app_settings, "max_loss_pct",                float(v)),
        "max_hold_hours":              lambda v: setattr(app_settings, "max_hold_hours",              float(v)),
        "trading_mode":                lambda v: setattr(app_settings, "trading_mode",                v if v in ("paper", "testnet", "live") else "paper"),
        "live_trading_armed":          lambda v: setattr(app_settings, "live_trading_armed",          v == "1"),
        "paper_mode":                  lambda v: setattr(app_settings, "paper_mode",                  v == "1"),
        "paper_initial_balance_usd":   lambda v: setattr(app_settings, "paper_initial_balance_usd",   float(v)),
        "telegram_bot_token":          lambda v: setattr(app_settings, "telegram_bot_token",          v),
        "telegram_chat_id":            lambda v: setattr(app_settings, "telegram_chat_id",            v),
        "bark_device_key":             lambda v: setattr(app_settings, "bark_device_key",             v),
        "bark_server_url":             lambda v: setattr(app_settings, "bark_server_url",             v),
        "max_positions_per_pair":      lambda v: setattr(app_settings, "max_positions_per_pair",      int(v)),
        "add_position_z_step":         lambda v: setattr(app_settings, "add_position_z_step",         float(v)),
        "gradient_size_ratios":        lambda v: setattr(app_settings, "gradient_size_ratios",        v),
    }
    async with AsyncSessionLocal() as db:
        for key, apply_fn in _strategy_setting_keys.items():
            result = await db.execute(select(SystemSetting).where(SystemSetting.key == key))
            s = result.scalar_one_or_none()
            if s:
                try:
                    apply_fn(s.value)
                    logger.info(f"恢复设置：{key} = {s.value}")
                except Exception as e:
                    logger.warning(f"恢复设置 {key} 失败: {e}")

    # 同步恢复的通知 Token 到运行时实例
    if app_settings.telegram_bot_token:
        _telegram_notifier.token = app_settings.telegram_bot_token
        _telegram_notifier.chat_id = app_settings.telegram_chat_id

    # 以 trading_mode 为单一事实来源，派生 paper_mode，并应用全局交易模式
    app_settings.paper_mode = (app_settings.trading_mode == "paper")
    switch = await exchange_manager.apply_trading_mode(app_settings.trading_mode)
    _mode_label = {"paper": "模拟盘", "testnet": "测试网", "live": "实盘"}.get(app_settings.trading_mode, app_settings.trading_mode)
    logger.info(f"全局交易模式：{_mode_label}（{app_settings.trading_mode}）")
    if switch.get("failed"):
        logger.warning(f"⚠️  以下交易所切换/重连失败（请检查 API Key）：{switch['failed']}")

    if app_settings.trading_mode == "paper":
        active = exchange_manager.active_exchanges()
        paper_balance.initialize(active, app_settings.paper_initial_balance_usd)
        logger.warning(
            f"⚠️  模拟盘模式：不下真实订单，虚拟余额每所 ${app_settings.paper_initial_balance_usd:,.0f}"
        )
    elif app_settings.trading_mode == "live":
        if app_settings.live_trading_armed:
            logger.warning("🔴🔴 实盘模式已武装：策略将下达真实订单，动用真实资金！")
        else:
            logger.warning("🔴 实盘模式（下单总开关未开启）：扫描运行但不会下真实单，需手动武装")

    # 首次扫描公共合约
    symbols = await scanner.scan()
    logger.info(f"扫描到 {len(symbols)} 个公共合约")

    # 启动行情服务
    # 注意：_poll_tickers 使用 fetch_tickers() 一次拿全部品种再本地过滤，
    # 监控 100 个与监控全部品种的 API 调用次数完全相同。
    # max_monitored_symbols=0 表示不限，由 scanner 的成交量过滤器决定实际数量。
    if symbols:
        cap = app_settings.max_monitored_symbols
        monitored = symbols[:cap] if cap > 0 else symbols
        await market_data.start(monitored)
        logger.info(f"行情监控：{len(monitored)} 个品种（上限配置：{'不限' if cap == 0 else cap}）")

    # 启动价差统计服务（15 分钟快照，保留 7 天）
    await spread_stats.start()

    # 启动合约扫描循环（后台）
    asyncio.create_task(scanner.run_loop())

    # 注入通知函数到策略运行器
    runner.set_notify(notify)

    # 启动 WebSocket 快照广播
    asyncio.create_task(realtime_snapshot_loop())

    # 定期检查资金失衡（每 10 分钟）
    asyncio.create_task(_fund_balance_monitor())

    # 测试网警告
    if exchange_manager.any_testnet_active():
        logger.warning("⚠️  当前有交易所运行在【测试网/Demo】模式，不会动用真实资金")
    else:
        logger.info("🔴 所有交易所均为【正式盘】模式")

    logger.info("=== 系统就绪，访问 http://0.0.0.0:8000/docs ===")
    yield

    # 关闭
    await spread_stats.stop()
    await market_data.stop()
    await runner.stop()
    await exchange_manager.close_all()
    logger.info("=== CryptoArbitrage 已停止 ===")


async def _fund_balance_monitor():
    while True:
        await asyncio.sleep(600)
        imbalance = await risk_manager.check_fund_imbalance()
        if imbalance:
            msg = (
                f"账户资金失衡警告\n"
                f"{imbalance['rich_exchange']}: ${imbalance['rich_amount']}\n"
                f"{imbalance['poor_exchange']}: ${imbalance['poor_amount']}\n"
                f"偏差: {imbalance['imbalance_pct']}%"
            )
            await notify(msg, is_alert=True)


app = FastAPI(
    title="CryptoArbitrage",
    description="加密货币跨平台合约套利系统",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(exchanges.router, prefix="/api")
app.include_router(strategies.router, prefix="/api")
app.include_router(positions.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(backtest.router, prefix="/api")
app.include_router(settings_router.router, prefix="/api")
app.include_router(opportunities_router.router, prefix="/api")
app.include_router(market_data_router.router, prefix="/api")


@app.websocket("/ws")
async def websocket_route(websocket: WebSocket):
    await ws_endpoint(websocket)


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "testnet_active": exchange_manager.any_testnet_active(),
        "active_exchanges": exchange_manager.active_exchanges(),
        "common_symbols": len(scanner.get_common_symbols()),
        "runner": runner.get_status(),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host=app_settings.host,
        port=app_settings.port,
        reload=app_settings.debug,
    )
