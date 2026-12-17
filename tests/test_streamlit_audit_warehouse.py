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
from n_logi_pro.ui_streamlit import audit_warehouse_action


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


def test_streamlit_audit_warehouse_action_threshold_and_expired(tmp_path: Path) -> None:
    service = _build_service(tmp_path / "ui_audit_wh.db")
    wh = service.warehouse_repo.save(Warehouse(id=None, name="D?p?t UI Audit", location="M?d?a"))
    zone = service.zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-AUD-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=100.0,
        )
    )
    prod = service.product_repo.save(
        Product(id=None, sku="NPK-15", name="Engrais NPK 15-15-15", product_type="fertilizer", unit="kg")
    )

    now = datetime.now(timezone.utc)
    # 70 kg / 100 kg = 70% d'utilisation
    service.batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-AUD-1",
            quantity=70.0,
            reserved_quantity=0.0,
            expires_at=now + timedelta(days=20),
        )
    )
    # 1 lot expir?
    service.batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-AUD-EXP",
            quantity=5.0,
            reserved_quantity=0.0,
            expires_at=now - timedelta(days=3),
        )
    )

    assert wh.id is not None

    res_high = audit_warehouse_action(service, warehouse_id=int(wh.id), threshold=0.95, within_days=7)
    audit_high = res_high["audit"]
    assert isinstance(audit_high, dict)
    assert len(audit_high["saturated_zones"]) == 0
    assert int(audit_high["expired_batch_count"]) == 1

    res_low = audit_warehouse_action(service, warehouse_id=int(wh.id), threshold=0.50, within_days=7)
    audit_low = res_low["audit"]
    assert isinstance(audit_low, dict)
    assert len(audit_low["saturated_zones"]) == 1

    with pytest.raises(Exception):
        audit_warehouse_action(service, warehouse_id=999999)
