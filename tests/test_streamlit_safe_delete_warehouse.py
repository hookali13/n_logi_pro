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
from n_logi_pro.ui_streamlit import safe_delete_warehouse_action


def _build_service(
    db_file: Path,
) -> tuple[StockService, WarehouseRepositoryImpl, StorageZoneRepositoryImpl, StockBatchRepositoryImpl]:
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
    return service, wh_repo, zone_repo, batch_repo


def test_streamlit_safe_delete_warehouse_blocks_when_occupied_then_deletes_empty(tmp_path: Path) -> None:
    service, wh_repo, zone_repo, batch_repo = _build_service(tmp_path / "ui_safe_del_wh.db")
    wh = wh_repo.save(Warehouse(id=None, name="D?p?t UI Suppression", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-DEL-WH",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = service.product_repo.save(
        Product(id=None, sku="DAP-18", name="Engrais DAP", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-DEL-WH-1",
            quantity=50.0,
            reserved_quantity=0.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=40),
        )
    )

    assert wh.id is not None and zone.id is not None and batch.id is not None

    # Bloqu? tant que le lot et la zone existent
    with pytest.raises(Exception):
        safe_delete_warehouse_action(service, int(wh.id))

    # safe_delete_batch refuse un lot non vide
    with pytest.raises(ValueError):
        service.safe_delete_batch(int(batch.id))

    # Vider le lot (ajustement n?gatif de -50.0 ou mise ? 0.0 via le repo)
    emptied_batch = StockBatch(
        id=batch.id,
        product_id=batch.product_id,
        zone_id=batch.zone_id,
        batch_code=batch.batch_code,
        quantity=0.0,
        reserved_quantity=0.0,
        expires_at=batch.expires_at,
    )
    batch_repo.save(emptied_batch)

    service.safe_delete_batch(int(batch.id))
    service.safe_delete_zone(int(zone.id))

    outcome = safe_delete_warehouse_action(service, int(wh.id))
    assert outcome["deleted"] is True
    assert wh_repo.get_by_id(int(wh.id)) is None

    # Identifiant inexistant -> exception
    with pytest.raises(Exception):
        safe_delete_warehouse_action(service, 999999)
