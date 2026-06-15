from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.strategies.runner import runner
from backend.config.settings import settings
from backend.database.db import get_db
from backend.database.models import SystemSetting
from backend.core.paper_balance import paper_balance
from backend.core.exchange_manager import exchange_manager

router = APIRouter(prefix="/strategies", tags=["strategies"])


async def _upsert_settings(db: AsyncSession, kv: dict[str, str]):
    """批量 upsert SystemSetting（key-value 对）"""
    for key, val in kv.items():
        result = await db.execute(select(SystemSetting).where(SystemSetting.key == key))
        record = result.scalar_one_or_none()
        if record:
            record.value = val
        else:
            db.add(SystemSetting(key=key, value=val))
    await db.commit()


class PositionSizeRequest(BaseModel):
    position_size_pct: float           # 0.01 ~ 1.0（1% ~ 100%）
    balance_imbalance_threshold: float  # 0.01 ~ 0.50
    max_notional_usd: float = 0.0      # 0 = 不限


class StrategyToggleRequest(BaseModel):
    enabled: bool


@router.get("/status")
async def get_status():
    return runner.get_status()


@router.post("/start")
async def start_runner():
    await runner.start()
    return {"message": "策略运行器已启动"}


@router.post("/stop")
async def stop_runner():
    await runner.stop()
    return {"message": "策略运行器已停止"}


@router.post("/position-size")
async def set_position_size(body: PositionSizeRequest, db: AsyncSession = Depends(get_db)):
    """设置百分比开仓比例和余额失衡告警阈值（持久化，重启后保留）"""
    if not (0.001 <= body.position_size_pct <= 1.0):
        raise HTTPException(status_code=400, detail="开仓比例须在 0.1% ~ 100% 之间")
    if not (0.01 <= body.balance_imbalance_threshold <= 0.50):
        raise HTTPException(status_code=400, detail="失衡阈值须在 1% ~ 50% 之间")
    settings.position_size_pct = body.position_size_pct
    settings.balance_imbalance_threshold = body.balance_imbalance_threshold
    settings.max_notional_usd = max(0.0, body.max_notional_usd)
    await _upsert_settings(db, {
        "position_size_pct":            str(body.position_size_pct),
        "balance_imbalance_threshold":  str(body.balance_imbalance_threshold),
        "max_notional_usd":             str(body.max_notional_usd),
    })
    return {
        "position_size_pct":            settings.position_size_pct,
        "balance_imbalance_threshold":  settings.balance_imbalance_threshold,
        "max_notional_usd":             settings.max_notional_usd,
    }


@router.get("/spread-close-mode")
async def get_spread_close_mode():
    return {"mode": settings.spread_close_mode}


@router.post("/spread-close-mode")
async def set_spread_close_mode(body: dict, db: AsyncSession = Depends(get_db)):
    mode = body.get("mode", "conservative")
    if mode not in ("conservative", "aggressive"):
        raise HTTPException(status_code=400, detail="mode 须为 conservative 或 aggressive")
    settings.spread_close_mode = mode
    await _upsert_settings(db, {"spread_close_mode": mode})
    return {"mode": settings.spread_close_mode}


_VALID_MODES = ("paper", "testnet", "live")


class TradingModeRequest(BaseModel):
    mode: str                       # paper | testnet | live
    confirm_live: bool = False      # 切到实盘必须为 True（二次确认）
    initial_balance_usd: float = 0.0  # paper 模式下可顺带设置初始虚拟余额（0 = 沿用）


class LiveArmRequest(BaseModel):
    armed: bool


def _trading_mode_status() -> dict:
    return {
        "mode":               settings.trading_mode,
        "live_trading_armed": settings.live_trading_armed,
        "paper_mode":         settings.paper_mode,
        "initial_balance_usd": settings.paper_initial_balance_usd,
        "balances":           paper_balance.snapshot() if settings.paper_mode else {},
        "active_exchanges":   exchange_manager.active_exchanges(),
        "any_testnet":        exchange_manager.any_testnet_active(),
    }


@router.get("/trading-mode")
async def get_trading_mode():
    return _trading_mode_status()


@router.post("/trading-mode")
async def set_trading_mode(body: TradingModeRequest, db: AsyncSession = Depends(get_db)):
    """切换全局交易模式：paper(模拟盘) / testnet(测试网) / live(实盘)。"""
    mode = body.mode
    if mode not in _VALID_MODES:
        raise HTTPException(status_code=400, detail=f"mode 须为 {_VALID_MODES} 之一")
    if runner._active_trades:
        raise HTTPException(status_code=400, detail="有活跃仓位，请先平仓后再切换模式")
    if mode == "live" and not body.confirm_live:
        raise HTTPException(status_code=400, detail="切换到实盘需二次确认（confirm_live=true）")

    # 更新设置
    settings.trading_mode = mode
    settings.paper_mode = (mode == "paper")
    if mode != "live":
        # 离开实盘自动解除下单总开关，防止下次误入实盘直接下单
        settings.live_trading_armed = False
    if body.initial_balance_usd > 0:
        settings.paper_initial_balance_usd = body.initial_balance_usd

    # 编排交易所端点与行情来源
    result = await exchange_manager.apply_trading_mode(mode)

    # 模拟盘：初始化虚拟余额（若尚无）
    if mode == "paper":
        active = exchange_manager.active_exchanges()
        if not paper_balance.snapshot():
            paper_balance.initialize(active, settings.paper_initial_balance_usd)

    await _upsert_settings(db, {
        "trading_mode":              mode,
        "live_trading_armed":        "0",   # 切换模式后总开关复位
        "paper_mode":                "1" if settings.paper_mode else "0",
        "paper_initial_balance_usd": str(settings.paper_initial_balance_usd),
    })

    status = _trading_mode_status()
    status["switch_result"] = result
    return status


@router.post("/live-arm")
async def arm_live_trading(body: LiveArmRequest, db: AsyncSession = Depends(get_db)):
    """实盘下单总开关。仅 trading_mode=live 时可武装；武装后策略才会下真实订单。"""
    if body.armed and settings.trading_mode != "live":
        raise HTTPException(status_code=400, detail="仅实盘模式可开启下单总开关")
    settings.live_trading_armed = body.armed
    await _upsert_settings(db, {"live_trading_armed": "1" if body.armed else "0"})
    return {"live_trading_armed": settings.live_trading_armed, "mode": settings.trading_mode}


class PaperModeRequest(BaseModel):
    enabled: bool
    initial_balance_usd: float = 10_000.0
    reset_balances: bool = False   # True = 重置虚拟余额（即使已有交易记录）


@router.get("/paper-mode")
async def get_paper_mode():
    return {
        "enabled":             settings.paper_mode,
        "initial_balance_usd": settings.paper_initial_balance_usd,
        "balances":            paper_balance.snapshot() if settings.paper_mode else {},
    }


@router.post("/paper-mode")
async def set_paper_mode(body: PaperModeRequest, db: AsyncSession = Depends(get_db)):
    """开启/关闭模拟盘模式。开启时初始化或重置虚拟余额。"""
    if runner._active_trades:
        raise HTTPException(status_code=400, detail="有活跃仓位，请先平仓后再切换模式")

    settings.paper_mode = body.enabled
    settings.paper_initial_balance_usd = body.initial_balance_usd

    if body.enabled:
        # 模拟盘与 testnet 无关，始终使用真实行情
        await exchange_manager.enable_real_market_data()
        active_exchanges = exchange_manager.active_exchanges()
        if body.reset_balances or not paper_balance.snapshot():
            await runner.discard_paper_trades()
            paper_balance.reset(active_exchanges, body.initial_balance_usd)
        else:
            paper_balance.initialize(active_exchanges, body.initial_balance_usd)
    else:
        # 关闭模拟盘时恢复交易所原始行情（testnet/真实由 exchanges.yaml 决定）
        await exchange_manager.disable_real_market_data()

    await _upsert_settings(db, {
        "paper_mode":                "1" if body.enabled else "0",
        "paper_initial_balance_usd": str(body.initial_balance_usd),
    })

    return {
        "enabled":             settings.paper_mode,
        "initial_balance_usd": settings.paper_initial_balance_usd,
        "balances":            paper_balance.snapshot() if settings.paper_mode else {},
    }


class PaperResetRequest(BaseModel):
    initial_balance_usd: float = 0.0  # 0 = 沿用当前设置


@router.post("/paper-rebalance")
async def rebalance_paper_balances():
    """均衡各交易所虚拟余额（取平均值），差异小于失衡阈值时跳过"""
    if not settings.paper_mode:
        raise HTTPException(status_code=400, detail="当前不在模拟盘模式")
    result = paper_balance.rebalance(settings.balance_imbalance_threshold)
    return result


@router.post("/paper-reset")
async def reset_paper_balances(body: PaperResetRequest = PaperResetRequest(), db: AsyncSession = Depends(get_db)):
    """重置虚拟余额（可同时更新初始金额）。同时丢弃所有旧 paper 仓位，避免重启后恢复旧数据。"""
    if not settings.paper_mode:
        raise HTTPException(status_code=400, detail="当前不在模拟盘模式")
    discarded = await runner.discard_paper_trades()
    if body.initial_balance_usd > 0:
        settings.paper_initial_balance_usd = body.initial_balance_usd
        await _upsert_settings(db, {"paper_initial_balance_usd": str(body.initial_balance_usd)})
    active_exchanges = exchange_manager.active_exchanges()
    paper_balance.reset(active_exchanges, settings.paper_initial_balance_usd)
    return {
        "reset": True,
        "discarded_trades": discarded,
        "initial_balance_usd": settings.paper_initial_balance_usd,
        "balances": paper_balance.snapshot(),
    }


class ScanParamsRequest(BaseModel):
    min_spread_pct: float   # e.g. 0.005 = 0.5%


@router.get("/scan-params")
async def get_scan_params():
    return {"min_spread_pct": settings.min_spread_pct}


@router.post("/scan-params")
async def set_scan_params(body: ScanParamsRequest, db: AsyncSession = Depends(get_db)):
    """更新最小价差阈值（持久化）"""
    if not (0.0005 <= body.min_spread_pct <= 0.10):
        raise HTTPException(status_code=400, detail="价差阈值须在 0.05% ~ 10% 之间")
    settings.min_spread_pct = body.min_spread_pct
    await _upsert_settings(db, {"min_spread_pct": str(body.min_spread_pct)})
    return {"min_spread_pct": settings.min_spread_pct}


class RiskParamsRequest(BaseModel):
    max_loss_pct: float    # e.g. 0.10 = 10%
    max_hold_hours: float  # e.g. 24.0


@router.post("/risk-params")
async def set_risk_params(body: RiskParamsRequest, db: AsyncSession = Depends(get_db)):
    """设置止损比例和最大持仓时间（持久化）"""
    if not (0.001 <= body.max_loss_pct <= 0.50):
        raise HTTPException(status_code=400, detail="止损比例须在 0.1% ~ 50% 之间")
    if not (0.5 <= body.max_hold_hours <= 168):
        raise HTTPException(status_code=400, detail="最大持仓时间须在 0.5h ~ 168h 之间")
    settings.max_loss_pct = body.max_loss_pct
    settings.max_hold_hours = body.max_hold_hours
    await _upsert_settings(db, {
        "max_loss_pct":    str(body.max_loss_pct),
        "max_hold_hours":  str(body.max_hold_hours),
    })
    return {"max_loss_pct": settings.max_loss_pct, "max_hold_hours": settings.max_hold_hours}


class GradientParamsRequest(BaseModel):
    max_positions_per_pair: int    # 1 ~ 10
    add_position_z_step: float     # 0.1 ~ 2.0，每槽额外 σ 倍数
    position_size_pct: float       # 0.01 ~ 1.0，梯度四槽合计占总余额比例
    gradient_size_ratios: str      # 逗号分隔整数，如 "1,2,4,8"


@router.get("/gradient-params")
async def get_gradient_params():
    return {
        "max_positions_per_pair": settings.max_positions_per_pair,
        "add_position_z_step":    settings.add_position_z_step,
        "position_size_pct":      settings.position_size_pct,
        "gradient_size_ratios":   settings.gradient_size_ratios,
    }


@router.post("/gradient-params")
async def set_gradient_params(body: GradientParamsRequest, db: AsyncSession = Depends(get_db)):
    """设置梯度开仓参数（持久化）"""
    if not (1 <= body.max_positions_per_pair <= 10):
        raise HTTPException(status_code=400, detail="最大仓位数须在 1 ~ 10 之间")
    if not (0.1 <= body.add_position_z_step <= 2.0):
        raise HTTPException(status_code=400, detail="加仓步长须在 0.1 ~ 2.0 之间")
    if not (0.01 <= body.position_size_pct <= 1.0):
        raise HTTPException(status_code=400, detail="总仓位比例须在 1% ~ 100% 之间")
    # 验证比例格式
    try:
        parts = [float(x.strip()) for x in body.gradient_size_ratios.split(",") if x.strip()]
        if len(parts) < 1:
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=400, detail="gradient_size_ratios 格式错误，示例：'1,2,4,8'")
    settings.max_positions_per_pair  = body.max_positions_per_pair
    settings.add_position_z_step     = body.add_position_z_step
    settings.position_size_pct       = body.position_size_pct
    settings.gradient_size_ratios    = body.gradient_size_ratios
    await _upsert_settings(db, {
        "max_positions_per_pair": str(body.max_positions_per_pair),
        "add_position_z_step":    str(body.add_position_z_step),
        "position_size_pct":      str(body.position_size_pct),
        "gradient_size_ratios":   body.gradient_size_ratios,
    })
    return {
        "max_positions_per_pair": settings.max_positions_per_pair,
        "add_position_z_step":    settings.add_position_z_step,
        "position_size_pct":      settings.position_size_pct,
        "gradient_size_ratios":   settings.gradient_size_ratios,
    }


@router.post("/{strategy_name}/toggle")
async def toggle_strategy(strategy_name: str, body: StrategyToggleRequest):
    valid = {"spread"}
    if strategy_name not in valid:
        raise HTTPException(status_code=404, detail=f"未知策略: {strategy_name}")
    if body.enabled:
        runner.enable_strategy(strategy_name)
    else:
        runner.disable_strategy(strategy_name)
    return {"strategy": strategy_name, "enabled": body.enabled}
