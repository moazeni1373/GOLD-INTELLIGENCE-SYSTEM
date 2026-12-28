from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GIS_",
        env_file=".env",
        extra="ignore",
    )

    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 5432
    DB_NAME: str = "gis"
    DB_USER: str = "gis_admin"
    DB_PASSWORD: str

    DB_SSLMODE: str = "disable"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    TWELVE_DATA_API_KEY: str | None = None

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.DB_USER,
            password=self.DB_PASSWORD,
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
            query={"sslmode": self.DB_SSLMODE},
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
