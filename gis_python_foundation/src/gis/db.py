from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from gis.config import get_settings

class Base(DeclarativeBase):
    pass

settings = get_settings()
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=2,
    pool_recycle=1800,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

def check_database() -> dict[str, str]:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT current_database() AS database, current_user AS username, version() AS version")
        ).mappings().one()
    return {
        "status": "ok",
        "database": row["database"],
        "username": row["username"],
        "postgres_version": row["version"].split(",")[0],
    }
