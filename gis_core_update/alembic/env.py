from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from gis.config import get_settings

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# GIS uses SQLAlchemy Core and hand-authored, reviewed migrations.
# There is intentionally no ORM metadata and Alembic autogeneration is not used.
target_metadata = None


def database_url() -> str:
    return get_settings().database_url.render_as_string(hide_password=False)


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table_schema="system",
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = database_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            version_table_schema="system",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
