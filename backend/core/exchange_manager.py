import asyncio
import os
import yaml
import ccxt.async_support as ccxt
from pathlib import Path
from typing import Optional
import logging

logger = logging.getLogger(__name__)


async def _load_db_key(exchange_id: str) -> Optional[dict]:
    """从数据库读取 API Key（优先级高于 .env）"""
    try:
        from backend.database.db import AsyncSessionLocal
        from backend.database.models import ApiKeyRecord
        from sqlalchemy import select
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(ApiKeyRecord).where(ApiKeyRecord.exchange == exchange_id)
            )
            rec = result.scalar_one_or_none()
            if rec and rec.api_key:
                return {
                    "api_key": rec.api_key,
                    "api_secret": rec.api_secret,
                    "passphrase": rec.passphrase,
                    "is_testnet_key": rec.is_testnet_key,
                }
    except Exception as e:
        logger.debug(f"读取 DB Key 失败({exchange_id}): {e}")
    return None

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "backend" / "config" / "exchanges.yaml"

# 支持 sandbox_mode 的交易所（ccxt 原生支持）
_SANDBOX_SUPPORTED = {"binance", "bybit"}

# OKX Demo 通过请求头实现，不走 sandbox_mode
_OKX_DEMO_HEADER = {"x-simulated-trading": "1"}


class ExchangeManager:
    """管理所有交易所连接，支持动态启用/禁用 + 测试网/Demo 模式"""

    def __init__(self):
        self._config: dict = {}
        self._exchanges: dict[str, ccxt.Exchange] = {}
        self._spot_exchanges: dict[str, ccxt.Exchange] = {}
        # 公开行情实例：OKX demo 使用无 Demo 头的主网实例；真实行情模式下所有交易所均使用主网实例
        self._public_market_exchanges: dict[str, ccxt.Exchange] = {}
        # 记录由"真实行情模式"创建的实例，disable 时只删这些
        self._real_market_data_exchanges: set[str] = set()
        self._real_market_data_mode: bool = False
        self._enabled: dict[str, bool] = {}
        self._testnet: dict[str, bool] = {}  # 各所测试网状态
        self._load_config()

    def _load_config(self):
        with open(CONFIG_PATH, "r") as f:
            raw = yaml.safe_load(f)
        self._config = raw.get("exchanges", {})
        for name, cfg in self._config.items():
            self._enabled[name] = cfg.get("enabled", False)
            self._testnet[name] = cfg.get("testnet", False)

    def is_testnet(self, name: str) -> bool:
        return self._testnet.get(name, False)

    def any_testnet_active(self) -> bool:
        """是否有任意已连接的交易所处于测试网模式"""
        return any(
            self._testnet.get(name, False)
            for name in self._exchanges
        )

    async def _build_exchange(self, name: str, spot: bool = False) -> Optional[ccxt.Exchange]:
        cfg = self._config.get(name)
        if not cfg:
            return None

        use_testnet = cfg.get("testnet", False)

        # ── 优先读数据库 Key ──────────────────────────────────────
        db_key = await _load_db_key(name)
        if db_key:
            api_key = db_key["api_key"]
            api_secret = db_key["api_secret"]
            passphrase = db_key["passphrase"] or None
            # 如果 DB Key 是测试网 Key，沿用当前 testnet 配置
            logger.debug(f"{name}: 使用数据库 API Key")
        else:
            # ── 回退到 .env ───────────────────────────────────────
            if use_testnet and cfg.get("testnet_api_key_env"):
                api_key = os.getenv(cfg["testnet_api_key_env"], "")
                api_secret = os.getenv(cfg.get("testnet_api_secret_env", ""), "")
            else:
                api_key = os.getenv(cfg.get("api_key_env", ""), "")
                api_secret = os.getenv(cfg.get("api_secret_env", ""), "")

            passphrase = (
                os.getenv(cfg.get("passphrase_env", ""), "") or None
                if cfg.get("passphrase_env") else None
            )

        exchange_class = getattr(ccxt, name, None)
        if exchange_class is None:
            logger.warning(f"ccxt 不支持交易所: {name}")
            return None

        params: dict = {
            "apiKey": api_key,
            "secret": api_secret,
            "enableRateLimit": True,
            "options": {},
        }
        if passphrase:
            params["password"] = passphrase

        # OKX Demo 模式：注入模拟盘请求头
        if use_testnet and name == "okx":
            params["headers"] = _OKX_DEMO_HEADER

        if not spot:
            if name == "binance":
                params["options"]["defaultType"] = "future"
            elif name in ("okx", "bybit", "gate", "bitget", "mexc", "htx", "kucoin"):
                params["options"]["defaultType"] = "swap"

        ex = exchange_class(params)

        # Binance / Bybit：通过 ccxt sandbox_mode 切换测试网端点
        if use_testnet and name in _SANDBOX_SUPPORTED:
            ex.set_sandbox_mode(True)
            logger.debug(f"{name} sandbox_mode 已启用")

        return ex

    async def connect_all(self):
        tasks = [
            self._connect_exchange(name)
            for name, enabled in self._enabled.items()
            if enabled
        ]
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info(f"已连接交易所: {list(self._exchanges.keys())}")

    async def _connect_exchange(self, name: str):
        try:
            ex = await self._build_exchange(name)
            if ex is None:
                return

            # OKX Demo 特殊处理：公开行情端点拒绝 Demo 请求头
            # 用无 Demo 头的公开实例加载市场 + 用于行情拉取
            # 只加载 swap/spot，跳过 option（ccxt 4.4.20 解析 OKX OPTION 时 base=None 会崩溃）
            if name == "okx" and self._testnet.get(name):
                public_ex = ccxt.okx({
                    "options": {
                        "defaultType": "swap",
                        "fetchMarkets": ["swap", "spot"],   # 跳过 option/future/margin
                    },
                    "enableRateLimit": True,
                })
                await public_ex.load_markets()
                # 把市场数据注入 Demo 实例（用于下单验证）
                ex.markets = public_ex.markets
                ex.markets_by_id = public_ex.markets_by_id
                ex.symbols = public_ex.symbols
                ex.ids = public_ex.ids
                # 保留公开实例用于后续行情拉取（不关闭）
                old = self._public_market_exchanges.pop(name, None)
                if old:
                    await old.close()
                self._public_market_exchanges[name] = public_ex
                logger.debug("okx demo: 公开行情实例已就绪")
            else:
                await ex.load_markets()

            self._exchanges[name] = ex

            spot = await self._build_exchange(name, spot=True)
            if spot:
                if name == "okx" and self._testnet.get(name):
                    # spot 实例注入公开市场数据
                    pub = self._public_market_exchanges.get(name)
                    if pub:
                        spot.markets = pub.markets
                        spot.markets_by_id = pub.markets_by_id
                        spot.symbols = pub.symbols
                        spot.ids = pub.ids
                else:
                    await spot.load_markets()
                self._spot_exchanges[name] = spot

            mode = "【测试网】" if self._testnet.get(name) else "【正式盘】"
            logger.info(f"  ✓ {name} {mode} 连接成功 ({len(ex.markets)} 市场)")
        except Exception as e:
            logger.exception(f"  ✗ {name} 连接失败: {e}")

    async def enable_exchange(self, name: str) -> bool:
        if name not in self._config:
            return False
        self._enabled[name] = True
        await self._connect_exchange(name)
        self._save_config()
        # 如果当前处于真实行情模式，为新连接的交易所补建公开行情实例
        if self._real_market_data_mode and name in self._exchanges:
            if name not in self._public_market_exchanges:
                await self.enable_real_market_data()
        return name in self._exchanges

    async def disable_exchange(self, name: str):
        self._enabled[name] = False
        if name in self._exchanges:
            await self._exchanges[name].close()
            del self._exchanges[name]
        if name in self._spot_exchanges:
            await self._spot_exchanges[name].close()
            del self._spot_exchanges[name]
        self._save_config()

    async def set_testnet(self, name: str, enabled: bool) -> bool:
        """动态切换某个交易所的测试网模式，重新连接"""
        if name not in self._config:
            return False
        self._testnet[name] = enabled
        self._config[name]["testnet"] = enabled
        self._save_config()
        if name in self._exchanges:
            await self.disable_exchange(name)
            self._enabled[name] = True
            await self._connect_exchange(name)
        return name in self._exchanges

    def _save_config(self):
        for name in self._config:
            self._config[name]["enabled"] = self._enabled.get(name, False)
            self._config[name]["testnet"] = self._testnet.get(name, False)
        try:
            with open(CONFIG_PATH, "w") as f:
                yaml.dump({"exchanges": self._config}, f, allow_unicode=True)
        except OSError as e:
            # exchanges.yaml 在 Docker 中以 :ro 只读挂载，内存状态已更新，跳过磁盘写入
            logger.warning(f"无法写入 exchanges.yaml（只读挂载，跳过持久化）: {e}")

    def get_exchange(self, name: str) -> Optional[ccxt.Exchange]:
        return self._exchanges.get(name)

    def get_spot_exchange(self, name: str) -> Optional[ccxt.Exchange]:
        return self._spot_exchanges.get(name)

    def get_market_data_exchange(self, name: str) -> Optional[ccxt.Exchange]:
        """
        返回用于拉取公开行情的实例。
        OKX Demo 模式下返回无 Demo 请求头的公开实例；其他交易所返回普通实例。
        """
        if name in self._public_market_exchanges:
            return self._public_market_exchanges[name]
        return self._exchanges.get(name)

    def active_exchanges(self) -> list[str]:
        return list(self._exchanges.keys())

    def all_exchange_status(self) -> list[dict]:
        result = []
        for name, cfg in self._config.items():
            result.append({
                "id": name,
                "label": cfg.get("label", name),
                "enabled": self._enabled.get(name, False),
                "connected": name in self._exchanges,
                "testnet": self._testnet.get(name, False),
                "testnet_supported": name in _SANDBOX_SUPPORTED or name == "okx",
                # 是否正在使用主网公开行情实例
                "using_real_market_data": (
                    name in self._public_market_exchanges
                ),
            })
        return result

    async def fetch_balance(self, name: str) -> dict:
        ex = self._exchanges.get(name)
        if not ex:
            return {}
        try:
            balance = await ex.fetch_balance()
            usdt = balance.get("USDT", {})
            return {
                "exchange": name,
                "testnet": self._testnet.get(name, False),
                "total": usdt.get("total", 0.0),
                "free": usdt.get("free", 0.0),
                "used": usdt.get("used", 0.0),
            }
        except Exception as e:
            logger.error(f"获取 {name} 余额失败: {e}")
            return {}

    def is_real_market_data_mode(self) -> bool:
        return self._real_market_data_mode

    async def enable_real_market_data(self):
        """
        真实行情模式：为所有活跃交易所创建主网公开实例（无 API Key，不影响测试网下单）。
        _poll_tickers 的每次迭代都调用 get_market_data_exchange()，
        因此切换后下一轮轮询自动使用主网价格，无需重启任何任务。
        """
        self._real_market_data_mode = True
        active = list(self._exchanges.keys())

        for name in active:
            # 已有公开实例（OKX demo 已建主网实例）则跳过，不重复创建
            if name in self._public_market_exchanges:
                continue
            try:
                exchange_class = getattr(ccxt, name, None)
                if not exchange_class:
                    continue

                options: dict = {}
                extra_opts: dict = {}
                if name == "binance":
                    options["defaultType"] = "future"
                elif name == "okx":
                    options["defaultType"] = "swap"
                    extra_opts["fetchMarkets"] = ["swap", "spot"]   # 跳过 option (ccxt bug)
                else:
                    options["defaultType"] = "swap"

                pub = exchange_class({
                    "options": {**options, **extra_opts},
                    "enableRateLimit": True,
                })
                await pub.load_markets()
                self._public_market_exchanges[name] = pub
                self._real_market_data_exchanges.add(name)
                logger.info(f"  ✓ {name} 主网行情实例已就绪（真实行情模式）")
            except Exception as e:
                logger.warning(f"  ✗ {name} 主网行情实例创建失败: {e}")

        logger.info(
            f"真实行情模式已开启，新建 {len(self._real_market_data_exchanges)} 个主网实例"
            f"（OKX demo 等已有公开实例的交易所不重复创建）"
        )

    async def disable_real_market_data(self):
        """关闭真实行情模式，仅移除由 enable_real_market_data() 创建的实例"""
        self._real_market_data_mode = False
        for name in list(self._real_market_data_exchanges):
            pub = self._public_market_exchanges.pop(name, None)
            if pub:
                try:
                    await pub.close()
                except Exception:
                    pass
        self._real_market_data_exchanges.clear()
        logger.info("真实行情模式已关闭，恢复使用测试网行情")

    # ── 全局交易模式编排 ──────────────────────────────────────────
    async def apply_trading_mode(self, mode: str) -> dict:
        """
        根据全局交易模式编排各交易所端点与行情来源。幂等 + 自愈：
        无论之前处于何种状态，都把每个【已启用】交易所收敛到该模式应有的端点并确保在线。

        各模式下「支持测试网的交易所」的目标端点：
          paper   → 测试网端点（不下真实单，现有测试网 Key 可用即可保证连接在线；
                    行情另由主网公开实例提供，价格真实）
          testnet → 测试网端点（下真实测试单）
          live    → 主网端点（下真实单）
        不支持测试网的交易所始终连主网。

        返回 {"mode", "reconnected": [...], "failed": [...]}
        切到 live 时若 API Key 不匹配会重连失败，失败的交易所记入 failed（属预期）。
        """
        reconnected, failed = [], []
        want_testnet = (mode in ("paper", "testnet"))

        for name, enabled in list(self._enabled.items()):
            if not enabled:
                continue
            supports_testnet = (name in _SANDBOX_SUPPORTED or name == "okx")
            target = want_testnet and supports_testnet
            already_ok = (name in self._exchanges) and (self._testnet.get(name) == target)
            if already_ok:
                continue

            # 收敛端点并（重）连接
            self._testnet[name] = target
            self._config[name]["testnet"] = target
            if name in self._exchanges:
                await self.disable_exchange(name)
            self._enabled[name] = True
            await self._connect_exchange(name)
            if name in self._exchanges:
                reconnected.append(name)
            else:
                failed.append(name)
                logger.warning(f"[模式切换] {name} 切到{'测试网' if target else '主网'}后重连失败")

        self._save_config()

        # 行情来源：模拟盘用主网公开实例（真实行情）；测试网/实盘用交易所自身端点
        if mode == "paper":
            await self.enable_real_market_data()
        else:
            await self.disable_real_market_data()

        return {"mode": mode, "reconnected": reconnected, "failed": failed}

    async def close_all(self):
        for ex in self._exchanges.values():
            await ex.close()
        for ex in self._spot_exchanges.values():
            await ex.close()


exchange_manager = ExchangeManager()
