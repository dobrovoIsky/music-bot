from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession, AsyncEngine
from sqlalchemy.orm import declarative_base

DB_URL = "sqlite+aiosqlite:///taxi_music.db"

Base = declarative_base()


def create_db(db_url: str = DB_URL) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Create an async SQLAlchemy engine and session maker for a bot database."""
    db_engine = create_async_engine(db_url, echo=False)
    session_maker = async_sessionmaker(
        db_engine, class_=AsyncSession, expire_on_commit=False
    )
    return db_engine, session_maker


engine, AsyncSessionLocal = create_db(DB_URL)


async def init_db(target_engine: AsyncEngine = engine):
    """Initialize all database tables on the target engine."""
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session
