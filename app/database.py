from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

# sqlite is fine for this — swapping to postgres just means changing this URL
# SQLAlchemy handles the rest
DB_URL = "sqlite+aiosqlite:///./jobs.db"

engine = create_async_engine(DB_URL, connect_args={"check_same_thread": False})

SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def init_db():
    from app.models import Job  # noqa - needs to be imported so sqlalchemy sees it
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    async with SessionLocal() as session:
        yield session
