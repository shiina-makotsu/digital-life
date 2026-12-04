from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

SCHEMA_REVISION = "0013_presentation_installation"


def make_engine(url: str) -> Engine:
    return create_engine(
        url,
        connect_args={"connect_timeout": 3},
        pool_pre_ping=True,
        pool_timeout=3,
        hide_parameters=True,
    )


def verify_database(engine: Engine) -> None:
    with engine.connect() as connection:
        version = int(connection.execute(text("SHOW server_version_num")).scalar_one())
        if not 160000 <= version < 170000:
            raise RuntimeError("Digital Life requires PostgreSQL 16.")
        current = (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        )
        if current != [SCHEMA_REVISION]:
            raise RuntimeError(
                f"Run the migration to {SCHEMA_REVISION} before starting Digital Life."
            )
