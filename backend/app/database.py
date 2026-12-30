from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

engine = create_engine(
    settings.sqlalchemy_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    # poolers such as Neon's "-pooler" address don't keep prepared statements
    connect_args={"prepare_threshold": None},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_all_tables() -> None:
    """Create every table directly from the models.

    Used by the test suite only. Real databases are managed by Alembic:
    run `alembic upgrade head` (the Docker image does this on start).
    """
    import app.models  # noqa: F401  — registers every model on Base.metadata

    Base.metadata.create_all(bind=engine)
