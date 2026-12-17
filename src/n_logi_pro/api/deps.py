from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

from fastapi import Header
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from n_logi_pro.infrastructure import repositories_sqlite as repo_mod


def resolve_db_path(x_db_path: str | None = None) -> Path:
    raw = (
        x_db_path
        or os.environ.get("N_LOGI_PRO_DB_PATH")
        or os.environ.get("SQLITE_DB_PATH")
        or "n_logi_pro.db"
    )
    return Path(raw)


def get_db_session(
    x_db_path: str | None = Header(default=None, alias="X-DB-Path"),
) -> Generator[Session, None, None]:
    db_file = resolve_db_path(x_db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    db_mgr = repo_mod.DatabaseManager(str(db_file))
    engine = db_mgr.get_engine()
    try:
        repo_mod.Base.metadata.create_all(bind=engine, checkfirst=True)
    except OperationalError as exc:
        if "already exists" not in str(exc).lower():
            raise
    session_maker = db_mgr.get_session_maker()

    try:
        with session_maker() as session:
            yield session
    finally:
        try:
            engine.dispose()
        except Exception:
            pass
