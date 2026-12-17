from __future__ import annotations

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
from n_logi_pro.ui_streamlit import reconcile_batch_action


def _build_service(db_file: Path) -> tuple[StockService, StockBatchRepositoryImpl]:
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    mov_repo = StockMovementRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    service = StockService(
        warehouse_repo=wh_repo,
        zone_repo=zone_repo,
        product_repo=prod_repo,
        batch_repo=batch_repo,
        movement_repo=mov_repo,
    )
    return service, batch_repo


def test_streamlit_reconcile_batch_action_updates_quantity_and_handles_missing(tmp_path: Path) -> None:
    service, batch_repo = _build_service(tmp_path / "ui_reconcile_batch.db")
    wh = service.warehouse_repo.save(Warehouse(id=None, name="D?p?t UI R?concil", location="M?d?a"))
    zone = service.zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-REC",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    prod = service.product_repo.save(
        Product(id=None, sku="TSP-46", name="Engrais TSP 46", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-REC-1",
            quantity=120.0,
            reserved_quantity=0.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=50),
        )
    )

    assert batch.id is not None
    outcome = reconcile_batch_action(
        service,
        batch_id=int(batch.id),
        counted_quantity=95.0,
        reason="Comptage contradictoire UI",
    )
    assert float(outcome["updated_quantity"]) == pytest.approx(95.0)

    reloaded = batch_repo.get_by_id(int(batch.id))
    assert reloaded is not None
    assert float(reloaded.quantity) == pytest.approx(95.0)

    with pytest.raises(Exception):
        reconcile_batch_action(service, batch_id=999999, counted_quantity=50.0)
