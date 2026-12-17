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


def _build_res_env(tmp_path: Path):
    db_file = str(tmp_path / "reservations_release.db")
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
    wh = wh_repo.save(Warehouse(id=None, name="D?p?t R?servations", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-RES-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="SOP-50", name="Sulfate de Potassium", product_type="fertilizer", unit="kg")
    )
    return service, batch_repo, zone, prod


def test_release_all_reservations_for_batch_clears_active_reservation_and_allows_safe_delete(tmp_path: Path) -> None:
    service, batch_repo, zone, prod = _build_res_env(tmp_path)
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-RES-ALL",
            quantity=10.0,
            reserved_quantity=10.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
    )

    with pytest.raises(ValueError):
        service.safe_delete_batch(int(batch.id))

    released = service.release_all_reservations_for_batch(int(batch.id))
    assert released == pytest.approx(10.0)

    updated = batch_repo.get_by_id(int(batch.id))
    assert updated is not None
    assert float(updated.reserved_quantity or 0.0) == pytest.approx(0.0)

    # Deuxi?me appel idempotent sans r?servation active
    assert service.release_all_reservations_for_batch(int(batch.id)) == pytest.approx(0.0)

    # Ajustement du stock ? 0 puis suppression s?curis?e
    updated.quantity = 0.0
    batch_repo.save(updated)
    assert service.safe_delete_batch(int(batch.id)) is True


def test_release_all_reservations_for_batch_unknown_raises(tmp_path: Path) -> None:
    service, _, _, _ = _build_res_env(tmp_path)
    with pytest.raises(Exception):
        service.release_all_reservations_for_batch(999999)
