from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

W1_REVISION = "0001_w1"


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
            raise RuntimeError("W1 requires PostgreSQL 16.")
        current = (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        )
        if current != [W1_REVISION]:
            raise RuntimeError(f"Run the migration to {W1_REVISION} before starting W1.")
