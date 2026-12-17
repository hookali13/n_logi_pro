from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)
from n_logi_pro.ui_streamlit import export_warehouse_snapshot_action


def _build_service(db_file: Path) -> StockService:
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    mov_repo = StockMovementRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    return StockService(
        warehouse_repo=wh_repo,
        zone_repo=zone_repo,
        product_repo=prod_repo,
        batch_repo=batch_repo,
        movement_repo=mov_repo,
    )


def test_streamlit_export_warehouse_snapshot_action_returns_valid_json(tmp_path: Path) -> None:
    service = _build_service(tmp_path / "ui_export_snapshot.db")
    wh = service.warehouse_repo.save(Warehouse(id=None, name="D?p?t UI Snapshot", location="M?d?a"))
    zone = service.zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-SNAP-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=4000.0,
        )
    )
    prod = service.product_repo.save(
        Product(id=None, sku="UREE-46", name="Ur?e perl?e 46%", product_type="fertilizer", unit="kg")
    )
    service.batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-SNAP-1",
            quantity=300.0,
            reserved_quantity=50.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=25),
        )
    )

    assert wh.id is not None
    outcome = export_warehouse_snapshot_action(service, warehouse_id=int(wh.id), within_days=30)
    assert int(outcome["warehouse_id"]) == int(wh.id)

    parsed = json.loads(str(outcome["json_text"]))
    assert isinstance(parsed, dict)
    assert "D?p?t UI Snapshot" in json.dumps(parsed, ensure_ascii=False)

    with pytest.raises(Exception):
        export_warehouse_snapshot_action(service, warehouse_id=999999)
