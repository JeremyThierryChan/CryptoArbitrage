import logging
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import text
from backend.config.settings import settings
from backend.database.models import Base

logger = logging.getLogger(__name__)

engine = create_async_engine(
    settings.database_url,
    echo=False,
    connect_args={"check_same_thread": False},
)

AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)

# 需要确保存在的列：(table, column, sql_type)
_REQUIRED_COLUMNS = [
    ("arbitrage_trades", "notional_value", "REAL"),
    ("arbitrage_trades", "is_paper",       "INTEGER DEFAULT 0"),
    ("orders",           "phase",          "TEXT DEFAULT 'open'"),
]


async def _safe_migrate(conn):
    """为旧数据库添加缺失列（SQLite 不支持 ALTER TABLE ADD COLUMN IF NOT EXISTS）"""
    for table, col, col_type in _REQUIRED_COLUMNS:
        try:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
            logger.info(f"[迁移] {table}.{col} 已添加")
        except Exception as e:
            if "duplicate column" not in str(e).lower():
                logger.warning(f"[迁移] {table}.{col}: {e}")


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _safe_migrate(conn)


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
