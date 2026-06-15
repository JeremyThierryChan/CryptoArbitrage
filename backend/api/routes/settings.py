"""
API Key 管理路由。
前端填入的 Key 存入本地 SQLite，优先级高于 .env。
返回给前端时 secret 自动脱敏（仅显示前 4 后 4 位）。
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional

from backend.database.db import get_db
from backend.database.models import ApiKeyRecord, SystemSetting
from backend.core.exchange_manager import exchange_manager

router = APIRouter(prefix="/settings", tags=["settings"])


def _mask(val: str) -> str:
    """脱敏：前4后4，中间用 *** 代替"""
    if not val or len(val) < 8:
        return "***" if val else ""
    return val[:4] + "***" + val[-4:]


class ApiKeyIn(BaseModel):
    api_key: str
    api_secret: str
    passphrase: Optional[str] = ""
    is_testnet_key: bool = True     # True = 测试网 Key；False = 正式盘 Key


@router.get("/apikeys")
async def list_apikeys(db: AsyncSession = Depends(get_db)):
    """列出所有已保存的 API Key（脱敏）"""
    result = await db.execute(select(ApiKeyRecord))
    records = result.scalars().all()
    saved = {r.exchange: r for r in records}

    # 合并交易所配置列表，补全未录入的所
    all_exchanges = exchange_manager.all_exchange_status()
    return [
        {
            "exchange": ex["id"],
            "label": ex["label"],
            "has_key": ex["id"] in saved,
            "api_key_masked": _mask(saved[ex["id"]].api_key) if ex["id"] in saved else "",
            "has_secret": bool(saved[ex["id"]].api_secret) if ex["id"] in saved else False,
            "has_passphrase": bool(saved[ex["id"]].passphrase) if ex["id"] in saved else False,
            "is_testnet_key": saved[ex["id"]].is_testnet_key if ex["id"] in saved else True,
            "updated_at": str(saved[ex["id"]].updated_at) if ex["id"] in saved else None,
        }
        for ex in all_exchanges
    ]


@router.post("/apikeys/{exchange_id}")
async def save_apikey(
    exchange_id: str,
    body: ApiKeyIn,
    db: AsyncSession = Depends(get_db),
):
    """保存或更新某个交易所的 API Key，保存后自动重连"""
    all_ids = {ex["id"] for ex in exchange_manager.all_exchange_status()}
    if exchange_id not in all_ids:
        raise HTTPException(status_code=404, detail=f"不支持的交易所: {exchange_id}")

    result = await db.execute(
        select(ApiKeyRecord).where(ApiKeyRecord.exchange == exchange_id)
    )
    record = result.scalar_one_or_none()

    if record:
        record.api_key = body.api_key.strip()
        record.api_secret = body.api_secret.strip()
        record.passphrase = (body.passphrase or "").strip()
        record.is_testnet_key = body.is_testnet_key
    else:
        record = ApiKeyRecord(
            exchange=exchange_id,
            api_key=body.api_key.strip(),
            api_secret=body.api_secret.strip(),
            passphrase=(body.passphrase or "").strip(),
            is_testnet_key=body.is_testnet_key,
        )
        db.add(record)

    await db.commit()

    # 自动重连该交易所（使用新 Key）
    ex_status = next((e for e in exchange_manager.all_exchange_status() if e["id"] == exchange_id), None)
    if ex_status and ex_status["enabled"]:
        await exchange_manager.disable_exchange(exchange_id)
        await exchange_manager.enable_exchange(exchange_id)
        connected = exchange_id in exchange_manager.active_exchanges()
    else:
        connected = False

    return {
        "exchange": exchange_id,
        "saved": True,
        "connected": connected,
        "message": "Key 已保存" + ("，交易所已重新连接" if connected else "，请在交易所页面启用后连接"),
    }


@router.delete("/apikeys/{exchange_id}")
async def delete_apikey(exchange_id: str, db: AsyncSession = Depends(get_db)):
    """删除某个交易所的 API Key"""
    result = await db.execute(
        select(ApiKeyRecord).where(ApiKeyRecord.exchange == exchange_id)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="未找到该交易所的 Key 记录")

    await db.delete(record)
    await db.commit()

    # 断开连接（Key 已删除，连接无效）
    await exchange_manager.disable_exchange(exchange_id)

    return {"exchange": exchange_id, "deleted": True}


# ─── 真实行情模式 ──────────────────────────────────────────────────────────────

class MarketDataModeIn(BaseModel):
    enabled: bool


SETTING_KEY_MARKET_DATA_MODE = "real_market_data_mode"


_NOTIF_KEYS = ["telegram_bot_token", "telegram_chat_id", "bark_device_key", "bark_server_url"]


def _mask_token(val: str) -> str:
    if not val or len(val) < 6:
        return "***" if val else ""
    return val[:3] + "***" + val[-3:]


class NotificationConfig(BaseModel):
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    bark_device_key: Optional[str] = None
    bark_server_url: Optional[str] = None


@router.get("/notifications")
async def get_notification_config(db: AsyncSession = Depends(get_db)):
    """获取通知配置（Token 脱敏）"""
    result = await db.execute(
        select(SystemSetting).where(SystemSetting.key.in_(_NOTIF_KEYS))
    )
    rows = {r.key: r.value for r in result.scalars().all()}
    from backend.config.settings import settings as app_settings
    return {
        "telegram_bot_token_masked": _mask_token(rows.get("telegram_bot_token") or app_settings.telegram_bot_token),
        "telegram_bot_token_set":    bool(rows.get("telegram_bot_token") or app_settings.telegram_bot_token),
        "telegram_chat_id":          rows.get("telegram_chat_id") or app_settings.telegram_chat_id,
        "bark_device_key_masked":    _mask_token(rows.get("bark_device_key") or app_settings.bark_device_key),
        "bark_device_key_set":       bool(rows.get("bark_device_key") or app_settings.bark_device_key),
        "bark_server_url":           rows.get("bark_server_url") or app_settings.bark_server_url,
    }


@router.post("/notifications")
async def save_notification_config(body: NotificationConfig, db: AsyncSession = Depends(get_db)):
    """保存通知配置并即时生效"""
    from backend.config.settings import settings as app_settings
    from backend.notifications.telegram_bot import telegram
    kv = {}
    if body.telegram_bot_token is not None:
        kv["telegram_bot_token"] = body.telegram_bot_token
        app_settings.telegram_bot_token = body.telegram_bot_token
        telegram.token = body.telegram_bot_token
        telegram.chat_id = body.telegram_chat_id or app_settings.telegram_chat_id
        telegram._base_url = f"https://api.telegram.org/bot{body.telegram_bot_token}"
    if body.telegram_chat_id is not None:
        kv["telegram_chat_id"] = body.telegram_chat_id
        app_settings.telegram_chat_id = body.telegram_chat_id
        telegram.chat_id = body.telegram_chat_id
    if body.bark_device_key is not None:
        kv["bark_device_key"] = body.bark_device_key
        app_settings.bark_device_key = body.bark_device_key
    if body.bark_server_url is not None:
        kv["bark_server_url"] = body.bark_server_url
        app_settings.bark_server_url = body.bark_server_url

    for key, val in kv.items():
        result = await db.execute(select(SystemSetting).where(SystemSetting.key == key))
        record = result.scalar_one_or_none()
        if record:
            record.value = val
        else:
            db.add(SystemSetting(key=key, value=val))
    await db.commit()
    return {"saved": True, "updated_keys": list(kv.keys())}


@router.post("/notifications/test")
async def test_notification():
    """发送一条测试通知，验证配置是否正确"""
    from backend.notifications.notifier import notify
    try:
        await notify("✅ 这是一条来自 CryptoArbitrage 的测试通知，配置正确！")
        return {"sent": True}
    except Exception as e:
        return {"sent": False, "error": str(e)}


@router.get("/market-data-mode")
async def get_market_data_mode():
    """获取当前行情数据模式"""
    return {
        "real_market_data_mode": exchange_manager.is_real_market_data_mode(),
        "description": (
            "开启时：行情价格来自主网公开 API（真实价格，无需 Key，不下单）。"
            "关闭时：行情来自各交易所的测试网实例（价格为模拟值）。"
        ),
    }


@router.post("/market-data-mode")
async def set_market_data_mode(body: MarketDataModeIn, db: AsyncSession = Depends(get_db)):
    """
    切换行情数据来源，并将设置持久化到数据库（重启后自动恢复）。
    - enabled=true  → 使用主网公开 API 获取真实价格（测试网账号仍用于下单）
    - enabled=false → 使用测试网实例的行情（价格为模拟值）
    """
    if body.enabled:
        await exchange_manager.enable_real_market_data()
    else:
        await exchange_manager.disable_real_market_data()

    # 持久化到 system_settings 表
    result = await db.execute(
        select(SystemSetting).where(SystemSetting.key == SETTING_KEY_MARKET_DATA_MODE)
    )
    record = result.scalar_one_or_none()
    if record:
        record.value = "1" if body.enabled else "0"
    else:
        db.add(SystemSetting(key=SETTING_KEY_MARKET_DATA_MODE, value="1" if body.enabled else "0"))
    await db.commit()

    return {
        "real_market_data_mode": body.enabled,
        "active_exchanges": exchange_manager.active_exchanges(),
        "message": (
            "已切换到真实主网行情数据（仅展示，不影响测试网下单）"
            if body.enabled
            else "已恢复使用测试网行情数据"
        ),
    }
