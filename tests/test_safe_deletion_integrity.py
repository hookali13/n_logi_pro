from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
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


def _build_env(tmp_path: Path):
    db_file = str(tmp_path / "integrity.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mov_repo = StockMovementRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    service = StockService(
        warehouse_repo=wh_repo,
        zone_repo=zone_repo,
        product_repo=prod_repo,
        batch_repo=batch_repo,
        movement_repo=mov_repo,
    )
    wh = wh_repo.save(Warehouse(id=None, name="Entrep?t Int?grit?", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-INT-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="UREE-46", name="Ur?e 46%", product_type="fertilizer", unit="kg")
    )
    return service, zone_repo, batch_repo, zone, prod


def test_safe_delete_batch_blocks_active_stock_and_reservation_then_allows_empty(tmp_path: Path) -> None:
    service, _, batch_repo, zone, prod = _build_env(tmp_path)
    exp = datetime.now(timezone.utc) + timedelta(days=20)

    b_active = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-ACTIF",
            quantity=50.0,
            reserved_quantity=0.0,
            expires_at=exp,
        )
    )
    with pytest.raises(ValueError, match="stock actif"):
        service.safe_delete_batch(int(b_active.id))

    b_reserved = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-RES",
            quantity=0.0,
            reserved_quantity=10.0,
            expires_at=exp,
        )
    )
    with pytest.raises(ValueError, match="r?servation active"):
        service.safe_delete_batch(int(b_reserved.id))

    b_empty = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-VIDE",
            quantity=0.0,
            reserved_quantity=0.0,
            expires_at=exp,
        )
    )
    assert service.safe_delete_batch(int(b_empty.id)) is True
    assert batch_repo.get_by_id(int(b_empty.id)) is None


def test_safe_delete_zone_blocks_active_and_reserved_batches_then_allows_empty_zone(tmp_path: Path) -> None:
    service, zone_repo, batch_repo, zone, prod = _build_env(tmp_path)
    exp = datetime.now(timezone.utc) + timedelta(days=20)

    b_active = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-Z-ACTIF",
            quantity=25.0,
            reserved_quantity=0.0,
            expires_at=exp,
        )
    )
    with pytest.raises(ValueError, match="lots actifs"):
        service.safe_delete_zone(int(zone.id))

    b_active.quantity = 0.0
    b_active.reserved_quantity = 5.0
    batch_repo.save(b_active)
    with pytest.raises(ValueError, match="r?servations actives"):
        service.safe_delete_zone(int(zone.id))

    b_active.reserved_quantity = 0.0
    batch_repo.save(b_active)
    with pytest.raises(ValueError, match=re.escape("lot(s) y sont encore rattach?s")):
        service.safe_delete_zone(int(zone.id))

    assert service.safe_delete_batch(int(b_active.id)) is True
    assert service.safe_delete_zone(int(zone.id)) is True
    assert zone_repo.get_by_id(int(zone.id)) is None

def test_safe_delete_product_blocks_attached_batches_then_allows_unused_product(tmp_path: Path) -> None:
    service, _, batch_repo, zone, prod = _build_env(tmp_path)
    exp = datetime.now(timezone.utc) + timedelta(days=20)

    b_active = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-P-ACTIF",
            quantity=40.0,
            reserved_quantity=0.0,
            expires_at=exp,
        )
    )
    with pytest.raises(ValueError, match="lots actifs"):
        service.safe_delete_product(int(prod.id))

    b_active.quantity = 0.0
    b_active.reserved_quantity = 12.0
    batch_repo.save(b_active)
    with pytest.raises(ValueError, match="r?servations actives"):
        service.safe_delete_product(int(prod.id))

    b_active.reserved_quantity = 0.0
    batch_repo.save(b_active)
    with pytest.raises(ValueError, match=re.escape("lot(s) y sont encore rattach?s")):
        service.safe_delete_product(int(prod.id))

    assert service.safe_delete_batch(int(b_active.id)) is True
    assert service.safe_delete_product(int(prod.id)) is True
    assert service.product_repo.get_by_id(int(prod.id)) is None

def test_safe_delete_warehouse_blocks_batches_and_zones_then_allows_empty_warehouse(tmp_path: Path) -> None:
    service, zone_repo, batch_repo, zone, prod = _build_env(tmp_path)
    exp = datetime.now(timezone.utc) + timedelta(days=20)
    wh_id = int(zone.warehouse_id)

    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-WH-1",
            quantity=15.0,
            reserved_quantity=0.0,
            expires_at=exp,
        )
    )
    with pytest.raises(ValueError, match="lots actifs"):
        service.safe_delete_warehouse(wh_id)

    batch.quantity = 0.0
    batch.reserved_quantity = 4.0
    batch_repo.save(batch)
    with pytest.raises(ValueError, match="r?servations actives"):
        service.safe_delete_warehouse(wh_id)

    batch.reserved_quantity = 0.0
    batch_repo.save(batch)
    with pytest.raises(ValueError, match=re.escape("lot(s) y sont encore rattach?s")):
        service.safe_delete_warehouse(wh_id)

    assert service.safe_delete_batch(int(batch.id)) is True
    with pytest.raises(ValueError, match=re.escape("zone(s) y sont encore rattach?es")):
        service.safe_delete_warehouse(wh_id)

    assert service.safe_delete_zone(int(zone.id)) is True
    assert service.safe_delete_warehouse(wh_id) is True
    assert service.warehouse_repo.get_by_id(wh_id) is None

