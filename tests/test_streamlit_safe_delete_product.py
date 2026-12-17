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
from n_logi_pro.ui_streamlit import safe_delete_product_action


def _build_service(
    db_file: Path,
) -> tuple[StockService, ProductRepositoryImpl, StockBatchRepositoryImpl]:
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
    return service, prod_repo, batch_repo


def test_streamlit_safe_delete_product_blocks_when_attached_then_deletes_unused(tmp_path: Path) -> None:
    service, prod_repo, batch_repo = _build_service(tmp_path / "ui_safe_del_prod.db")
    wh = service.warehouse_repo.save(Warehouse(id=None, name="D?p?t UI Produit", location="M?d?a"))
    zone = service.zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-DEL-PROD",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="KCL-60", name="Chlorure de potassium", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-DEL-PROD-1",
            quantity=40.0,
            reserved_quantity=0.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=35),
        )
    )

    assert prod.id is not None and batch.id is not None

    # Bloqu? tant qu'un lot est rattach? au produit
    with pytest.raises(Exception):
        safe_delete_product_action(service, int(prod.id))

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

    # Suppression r?ussie une fois le produit sans lot rattach?
    outcome = safe_delete_product_action(service, int(prod.id))
    assert outcome["deleted"] is True
    assert prod_repo.get_by_id(int(prod.id)) is None

    # Identifiant inexistant -> exception
    with pytest.raises(Exception):
        safe_delete_product_action(service, 999999)
