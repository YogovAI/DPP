"""SQLAlchemy engine, session factory, declarative Base, and migrations."""

import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.src.core import config  # noqa: F401  (ensures .env is loaded)


def make_database_url() -> URL:
    """Build a PostgreSQL URL without exposing special characters in credentials."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "postgres"),
        query={"sslmode": os.getenv("DB_SSLMODE", "require")},
    )


engine = create_engine(make_database_url(), pool_pre_ping=True, pool_recycle=1800)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_tables() -> None:
    """Create all DPP-owned tables and run idempotent schema migrations."""
    # Ensure all service models are registered on Base.metadata before create_all
    from backend.src.data_definitions import models as _dd_models  # noqa: F401
    from backend.src.extraction import models as _ex_models  # noqa: F401
    from backend.src.transformation import models as _tr_models  # noqa: F401
    from backend.src.loading import models as _ld_models  # noqa: F401

    try:
        Base.metadata.create_all(bind=engine)
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE data_definitions ADD COLUMN IF NOT EXISTS file_path VARCHAR(1024)")
            )
            conn.execute(
                text("ALTER TABLE data_definitions ADD COLUMN IF NOT EXISTS connection_details JSON")
            )
            conn.execute(
                text("ALTER TABLE transformation_targets ADD COLUMN IF NOT EXISTS source_definition_id INTEGER")
            )
            conn.execute(
                text("ALTER TABLE transformation_targets ADD COLUMN IF NOT EXISTS source_name VARCHAR(200)")
            )
            conn.execute(
                text("ALTER TABLE transformation_graphs ADD COLUMN IF NOT EXISTS target_table_names JSON")
            )
            conn.execute(
                text("ALTER TABLE loading_jobs ALTER COLUMN target_id DROP NOT NULL")
            )
            conn.execute(
                text("ALTER TABLE loading_jobs ADD COLUMN IF NOT EXISTS graph_id INTEGER")
            )
            conn.execute(
                text("ALTER TABLE loading_jobs ADD COLUMN IF NOT EXISTS target_definition_id INTEGER")
            )
            conn.execute(
                text("ALTER TABLE loading_jobs ADD COLUMN IF NOT EXISTS target_table_name VARCHAR(200)")
            )
    except Exception as exc:
        raise RuntimeError(
            "Could not connect to PostgreSQL or create the DPP tables. "
            "Check DB settings and the RDS network/security-group access."
        ) from exc
