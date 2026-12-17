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
from n_logi_pro.ui_streamlit import safe_delete_zone_action


def _build_service(
    db_file: Path,
) -> tuple[StockService, StorageZoneRepositoryImpl, StockBatchRepositoryImpl]:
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
    return service, zone_repo, batch_repo


def test_streamlit_safe_delete_zone_blocks_when_occupied_then_deletes_empty(tmp_path: Path) -> None:
    service, zone_repo, batch_repo = _build_service(tmp_path / "ui_safe_del_zone.db")
    wh = service.warehouse_repo.save(Warehouse(id=None, name="D?p?t UI Zone", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-DEL-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = service.product_repo.save(
        Product(id=None, sku="SOP-50", name="Sulfate de potassium", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-DEL-Z-1",
            quantity=60.0,
            reserved_quantity=0.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=40),
        )
    )

    assert zone.id is not None and batch.id is not None

    # Bloqu? tant qu'un lot est rattach? ? la zone
    with pytest.raises(Exception):
        safe_delete_zone_action(service, int(zone.id))

    # Vider puis supprimer le lot rattach?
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

    # Suppression r?ussie une fois la zone vide
    outcome = safe_delete_zone_action(service, int(zone.id))
    assert outcome["deleted"] is True
    assert zone_repo.get_by_id(int(zone.id)) is None

    # Identifiant inexistant -> exception
    with pytest.raises(Exception):
        safe_delete_zone_action(service, 999999)
