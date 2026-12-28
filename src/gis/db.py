from sqlalchemy import create_engine, text
from gis.config import get_settings

settings = get_settings()

# SQLAlchemy Core is the only database access pattern used by the GIS API.
# No DeclarativeBase or ORM model registry is required.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=2,
    pool_recycle=1800,
)


def check_database() -> dict[str, str]:
    with engine.connect() as connection:
        row = connection.execute(
            text(
                """
                SELECT
                    current_database() AS database,
                    current_user AS username,
                    version() AS version
                """
            )
        ).mappings().one()

    return {
        "status": "ok",
        "database": row["database"],
        "username": row["username"],
        "postgres_version": row["version"].split(",")[0],
    }
