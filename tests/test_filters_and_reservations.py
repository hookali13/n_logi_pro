from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from n_logi_pro.domain.exceptions import ExpiredBatchError, InsufficientStockError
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


def _setup_env(tmp_path: Path):
    db_file = str(tmp_path / "filters_res.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Filtres", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z1",
            compatible_product_types=["fertilizer", "agro"],
            max_capacity_kg=2000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z2",
            compatible_product_types=["fertilizer", "agro"],
            max_capacity_kg=2000.0,
        )
    )
    p1 = prod_repo.save(
        Product(id=None, sku="FERT-01", name="Engrais A", product_type="fertilizer", unit="kg")
    )
    p2 = prod_repo.save(
        Product(id=None, sku="AGRO-02", name="Intrant B", product_type="agro", unit="L")
    )

    now = datetime.now(timezone.utc)
    b_z1_p1_ok = batch_repo.save(
        StockBatch(
            id=None,
            product_id=p1.id,
            zone_id=z1.id,
            batch_code="B-Z1-P1-OK",
            quantity=100.0,
            expires_at=now + timedelta(days=15),
        )
    )
    b_z1_p1_exp = batch_repo.save(
        StockBatch(
            id=None,
            product_id=p1.id,
            zone_id=z1.id,
            batch_code="B-Z1-P1-EXP",
            quantity=40.0,
            expires_at=now - timedelta(days=1),
        )
    )
    b_z1_p2 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=p2.id,
            zone_id=z1.id,
            batch_code="B-Z1-P2",
            quantity=60.0,
            expires_at=now + timedelta(days=20),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p1.id,
            zone_id=z2.id,
            batch_code="B-Z2-P1",
            quantity=80.0,
            expires_at=now + timedelta(days=25),
        )
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, z1.id, p1.id, b_z1_p1_ok, b_z1_p1_exp


class TestCombinedFiltersAndReservations:
    def test_combined_filters_zone_product_and_exclude_expired(self, tmp_path: Path) -> None:
        service, z1_id, p1_id, _, _ = _setup_env(tmp_path)

        all_z1_p1 = service.find_batches(zone_id=z1_id, product_id=p1_id, exclude_expired=False)
        assert [b.batch_code for b in all_z1_p1] == ["B-Z1-P1-OK", "B-Z1-P1-EXP"]

        valid_z1_p1 = service.find_batches(zone_id=z1_id, product_id=p1_id, exclude_expired=True)
        assert [b.batch_code for b in valid_z1_p1] == ["B-Z1-P1-OK"]

    def test_reserve_and_release_stock_updates_available_quantity(self, tmp_path: Path) -> None:
        service, _, _, b_ok, _ = _setup_env(tmp_path)

        reserved = service.reserve_stock(b_ok.id, 35.0)
        assert reserved.reserved_quantity == pytest.approx(35.0)
        assert reserved.available_quantity == pytest.approx(65.0)

        with pytest.raises(InsufficientStockError):
            service.reserve_stock(b_ok.id, 70.0)

        released = service.release_stock(b_ok.id, 15.0)
        assert released.reserved_quantity == pytest.approx(20.0)
        assert released.available_quantity == pytest.approx(80.0)

        with pytest.raises(ValueError):
            service.release_stock(b_ok.id, 25.0)

    def test_reserve_expired_batch_raises(self, tmp_path: Path) -> None:
        service, _, _, _, b_exp = _setup_env(tmp_path)
        with pytest.raises(ExpiredBatchError):
            service.reserve_stock(b_exp.id, 5.0)
