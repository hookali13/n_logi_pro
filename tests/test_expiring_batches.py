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


def _setup_batches(tmp_path: Path):
    db_file = str(tmp_path / "expiring.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t P?remption", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-PER",
            compatible_product_types=["agro"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="PHY-99", name="Intrants Sensibles", product_type="agro", unit="L")
    )

    now = datetime.now(timezone.utc)
    b_expired = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-EXP-2J",
            quantity=20.0,
            expires_at=now - timedelta(days=2),
        )
    )
    b_soon_3d = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-SOON-3J",
            quantity=35.0,
            expires_at=now + timedelta(days=3),
        )
    )
    b_later_30d = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-LATER-30J",
            quantity=80.0,
            expires_at=now + timedelta(days=30),
        )
    )
    b_no_expiry = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-SANS-DATE",
            quantity=50.0,
            expires_at=None,
        )
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, batch_repo, b_expired, b_soon_3d, b_later_30d, b_no_expiry


class TestExpiringBatches:
    def test_list_only_expired_when_within_days_zero(self, tmp_path: Path) -> None:
        service, batch_repo, b_expired, _, _, _ = _setup_batches(tmp_path)
        repo_expired = batch_repo.list_expiring_or_expired(within_days=0)
        svc_expired = service.list_expiring_or_expired_batches(within_days=0)

        assert [b.batch_code for b in repo_expired] == [b_expired.batch_code]
        assert [b.batch_code for b in svc_expired] == [b_expired.batch_code]

    def test_list_expired_and_expiring_within_window_sorted(self, tmp_path: Path) -> None:
        service, _, b_expired, b_soon_3d, _, _ = _setup_batches(tmp_path)
        items = service.list_expiring_or_expired_batches(within_days=7)

        assert [b.batch_code for b in items] == [b_expired.batch_code, b_soon_3d.batch_code]

    def test_negative_within_days_raises_value_error(self, tmp_path: Path) -> None:
        service, batch_repo, _, _, _, _ = _setup_batches(tmp_path)
        with pytest.raises(ValueError):
            batch_repo.list_expiring_or_expired(within_days=-1)
        with pytest.raises(ValueError):
            service.list_expiring_or_expired_batches(within_days=-1)
