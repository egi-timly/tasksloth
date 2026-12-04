import os
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine


def data_dir() -> Path:
    """Database and sync credentials
    """
    storage_dir = os.getenv("FLET_APP_STORAGE_DATA")
    if storage_dir:
        directory = Path(storage_dir)
    else:
        directory = Path(__file__).resolve().parent / ".flet" / "storage" / "data"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


DB_PATH = data_dir() / "tasksloth.db"
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})


# Record of current columns for future proofing databases by appending newer columns
_ADDED_COLUMNS = [
    ("area", "position", "INTEGER NOT NULL DEFAULT 0"),
    ("project", "position", "INTEGER NOT NULL DEFAULT 0"),
    # Enums stored by name
    ("project", "status", "VARCHAR(8) NOT NULL DEFAULT 'active'"),
    ("task", "progress_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
    ("task", "progress_mode", "VARCHAR(7) NOT NULL DEFAULT 'percent'"),
    ("task", "progress_percent", "INTEGER NOT NULL DEFAULT 0"),
    ("task", "progress_total", "INTEGER NOT NULL DEFAULT 0"),
    ("task", "progress_done", "INTEGER NOT NULL DEFAULT 0"),
    ("task", "repeat_unit", "VARCHAR(5) NOT NULL DEFAULT 'none'"),
    ("task", "repeat_every", "INTEGER NOT NULL DEFAULT 1"),
    ("task", "repeat_weekdays", "VARCHAR NOT NULL DEFAULT ''"),
    ("task", "repeat_mode", "VARCHAR(11) NOT NULL DEFAULT 'until_done'"),
    ("task", "repeat_anchor", "DATE"),
    # Per-field change times for field-level sync merging (models.SyncedModel)
    ("area", "field_times", "JSON NOT NULL DEFAULT '{}'"),
    ("project", "field_times", "JSON NOT NULL DEFAULT '{}'"),
    ("task", "field_times", "JSON NOT NULL DEFAULT '{}'"),
    ("occurrence", "field_times", "JSON NOT NULL DEFAULT '{}'"),
    # Pinned stuff
    ("area", "on_today", "BOOLEAN NOT NULL DEFAULT 0"),
    ("project", "on_today", "BOOLEAN NOT NULL DEFAULT 0"),
    ("task", "draft", "BOOLEAN NOT NULL DEFAULT 0"),
]


def _add_missing_columns() -> None:
    with engine.begin() as conn:
        for table, column, definition in _ADDED_COLUMNS:
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if column not in existing:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def create_db_and_tables() -> None:
    import models  # noqa: F401

    SQLModel.metadata.create_all(engine)
    _add_missing_columns()


def get_session() -> Session:
    return Session(engine)
