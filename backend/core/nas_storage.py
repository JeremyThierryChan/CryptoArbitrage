"""
NAS CSV 存储辅助

按 {NAS_ROOT}/{exchange}/{symbol_safe}_1m.csv 组织 1m OHLCV 历史数据。
CSV 格式：ts,open,high,low,close,volume（ts 为 Unix 毫秒时间戳整数）

设计要点
- 增量追加：通过读最后一行获取最新时间戳，只下载更新部分
- 优雅降级：NAS 断连时 is_available() 返回 False，调用方保留内存缓存
- 采样读取：step 参数控制每 N 条取一条，降低内存与计算开销
"""

import csv
import os
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_HEADER = ("ts", "open", "high", "low", "close", "volume")


def symbol_to_safe(symbol: str) -> str:
    """BTC/USDT:USDT → BTC_USDT_USDT"""
    return symbol.replace("/", "_").replace(":", "_")


class NasStorage:

    def __init__(self, root: str):
        self._root = Path(root)
        # NAS 模式由 docker-compose.nas.yml overlay 设置 NAS_ENABLED=1 标识。
        # 仅 base compose（plain docker compose up）时该变量缺省 → 视为本地回退目录。
        self._nas_enabled = os.getenv("NAS_ENABLED", "0") == "1"

    # ── 可用性 ──────────────────────────────────────────────────────────

    def is_available(self) -> bool:
        """历史数据存储是否可读（NAS 或本地回退目录均算可用）。"""
        try:
            return self._root.is_dir()
        except OSError:
            return False

    def is_nas_mounted(self) -> bool:
        """
        是否真正挂载了 NAS（区别于本地自动创建的回退目录）。
        判定：启动时通过 overlay 启用了 NAS 模式(NAS_ENABLED=1) 且路径当前可访问。
        base compose 下 /app/data/historical 只是本地数据子目录，此处返回 False。
        """
        if not self._nas_enabled:
            return False
        try:
            return self._root.is_dir()
        except OSError:
            return False

    def storage_kind(self) -> str:
        """'nas' = 已挂载 NAS；'local' = 本地回退目录；'unavailable' = 路径不可用。"""
        if self.is_nas_mounted():
            return "nas"
        if self.is_available():
            return "local"
        return "unavailable"

    def has_data(self) -> bool:
        """目录下是否已有任何历史数据文件（用于区分空目录与有缓存）。"""
        try:
            for ex in self._root.iterdir():
                if ex.is_dir() and any(ex.glob("*_1m.csv")):
                    return True
            # 兼容旧版扁平 json/csv 布局
            return any(self._root.glob("*_1m.csv")) or any(self._root.glob("*_1h.json"))
        except OSError:
            return False

    # ── 路径辅助 ────────────────────────────────────────────────────────

    def _ex_dir(self, exchange: str) -> Path:
        d = self._root / exchange
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return d

    def csv_path(self, exchange: str, symbol: str) -> Path:
        return self._ex_dir(exchange) / f"{symbol_to_safe(symbol)}_1m.csv"

    # ── 增量辅助：读最后时间戳 ──────────────────────────────────────────

    def last_ts(self, exchange: str, symbol: str) -> Optional[int]:
        """返回 CSV 最后一行的 Unix 毫秒时间戳，文件不存在或为空时返回 None。"""
        p = self.csv_path(exchange, symbol)
        try:
            if not p.exists() or p.stat().st_size < 20:
                return None
            with open(p, "rb") as f:
                # 从文件末尾反向读取最后一行
                f.seek(-2, 2)
                while f.read(1) != b"\n":
                    f.seek(-2, 1)
                last_line = f.readline().decode().strip()
            col0 = last_line.split(",")[0]
            # 若最后一行是 header（文件只有 header），返回 None
            return None if col0 == "ts" else int(col0)
        except (OSError, ValueError, IndexError):
            return None

    # ── 写入 ────────────────────────────────────────────────────────────

    def append(self, exchange: str, symbol: str, rows: list[tuple]) -> int:
        """
        将 (ts_ms, open, high, low, close, volume) 追加到 CSV。
        新文件自动写入 header。返回实际写入条数（OSError → 0）。
        """
        if not rows:
            return 0
        p = self.csv_path(exchange, symbol)
        is_new = not p.exists() or p.stat().st_size == 0
        try:
            with open(p, "a", newline="") as f:
                w = csv.writer(f)
                if is_new:
                    w.writerow(_HEADER)
                w.writerows(rows)
            return len(rows)
        except OSError as e:
            logger.warning(f"NAS 写入失败 {exchange}/{symbol}: {e}")
            return 0

    # ── 读取 ────────────────────────────────────────────────────────────

    def read(
        self,
        exchange: str,
        symbol: str,
        since_ms: Optional[int] = None,
        step: int = 1,
    ) -> list[tuple]:
        """
        读取 CSV，返回 (ts_ms:int, open, high, low, close, volume) 列表。

        since_ms  仅返回 ts >= since_ms 的记录。
        step      每隔 N 条取一条（1=全量，60=有效 1h 分辨率）。
        """
        p = self.csv_path(exchange, symbol)
        if not p.exists():
            return []
        result: list[tuple] = []
        count = 0
        try:
            with open(p, "r") as f:
                reader = csv.reader(f)
                next(reader, None)  # skip header
                for row in reader:
                    if len(row) < 6:
                        continue
                    try:
                        ts = int(row[0])
                    except ValueError:
                        continue
                    if since_ms is not None and ts < since_ms:
                        continue
                    if count % step == 0:
                        try:
                            result.append((
                                ts,
                                float(row[1]), float(row[2]),
                                float(row[3]), float(row[4]),
                                float(row[5]),
                            ))
                        except ValueError:
                            pass
                    count += 1
        except OSError as e:
            logger.warning(f"NAS 读取失败 {exchange}/{symbol}: {e}")
        return result

    def read_as_map(
        self,
        exchange: str,
        symbol: str,
        since_ms: Optional[int] = None,
        step: int = 1,
    ) -> dict:
        """
        读取并返回 {datetime_utc: close_price} 字典，直接兼容 _compute_stats。
        """
        rows = self.read(exchange, symbol, since_ms=since_ms, step=step)
        return {
            datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc): close
            for ts_ms, _o, _h, _l, close, _v in rows
            if close and close > 0
        }

    # ── 元信息 ──────────────────────────────────────────────────────────

    def list_exchanges(self) -> list[str]:
        if not self.is_available():
            return []
        try:
            return [d.name for d in self._root.iterdir() if d.is_dir()]
        except OSError:
            return []

    def row_count(self, exchange: str, symbol: str) -> int:
        """返回 CSV 数据行数（不含 header），文件不存在返回 0。"""
        p = self.csv_path(exchange, symbol)
        if not p.exists():
            return 0
        try:
            with open(p, "r") as f:
                # subtract 1 for header
                return max(0, sum(1 for _ in f) - 1)
        except OSError:
            return 0


# ── 模块级单例（延迟初始化） ─────────────────────────────────────────────

_nas: Optional[NasStorage] = None


def get_nas() -> NasStorage:
    global _nas
    if _nas is None:
        from backend.config.settings import settings
        _nas = NasStorage(settings.historical_data_dir)
    return _nas
