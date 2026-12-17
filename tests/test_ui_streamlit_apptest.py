from __future__ import annotations

import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def _seed_db(db_file: Path) -> str:
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)
    wh = wh_repo.save(Warehouse(id=None, name="Depot AppTest", location="Blida"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-APP-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-APP-01", name="NPK AppTest", product_type="fertilizer", unit="kg")
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-APP-1",
            quantity=350.0,
            reserved_quantity=25.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=20),
        )
    )
    engine.dispose()
    return db_str


def test_ui_streamlit_renders_sections_with_apptest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_str = _seed_db(tmp_path / "ui_apptest.db")
    shutil.copy2(db_str, tmp_path / "n_logi_pro.db")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("N_LOGI_PRO_DB_PATH", db_str)
    monkeypatch.setenv("SQLITE_DB_PATH", db_str)
    ui_file = Path(__file__).resolve().parents[1] / "src" / "n_logi_pro" / "ui_streamlit.py"
    assert ui_file.is_file()
    at = AppTest.from_file(str(ui_file), default_timeout=15)
    at.run()
    assert len(at.exception) == 0, [e.message for e in at.exception]
    texts = [
        el.value
        for el in (
            *at.title,
            *at.header,
            *at.subheader,
            *at.markdown,
            *at.caption,
            *at.warning,
            *at.info,
            *at.success,
            *at.error,
        )
    ]
    assert "n_logi_pro" in "\n".join(str(t) for t in texts if t)

