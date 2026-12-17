from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from n_logi_pro.domain.exceptions import ExpiredBatchError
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
    db_file = str(tmp_path / "expiry.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="WH Expiry", location="Medea"))
    z1 = zone_repo.save(StorageZone(id=None, warehouse_id=wh.id, code="Z1", compatible_product_types=["agro"]))
    z2 = zone_repo.save(StorageZone(id=None, warehouse_id=wh.id, code="Z2", compatible_product_types=["agro"]))
    prod = prod_repo.save(Product(id=None, sku="PHY-EXP", name="Produit Phyto", product_type="agro", unit="L"))
    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, batch_repo, prod.id, z1.id, z2.id


class TestExpiredBatch:
    def test_persists_and_loads_expires_at(self, tmp_path: Path) -> None:
        _, batch_repo, prod_id, z1_id, _ = _setup_env(tmp_path)
        exp_dt = datetime.now(timezone.utc) + timedelta(days=30)
        saved = batch_repo.save(
            StockBatch(
                id=None,
                product_id=prod_id,
                zone_id=z1_id,
                batch_code="LOT-VALID",
                quantity=50.0,
                expires_at=exp_dt,
            )
        )
        assert saved.id is not None
        assert saved.expires_at is not None

        fetched = batch_repo.get_by_id(saved.id)
        assert fetched is not None
        assert fetched.expires_at is not None
        assert abs((fetched.expires_at - exp_dt).total_seconds()) < 1.0

    def test_expired_batch_blocks_inbound_outbound_transfer_and_adjustment(self, tmp_path: Path) -> None:
        service, batch_repo, prod_id, z1_id, z2_id = _setup_env(tmp_path)
        past_dt = datetime.now(timezone.utc) - timedelta(days=1)
        expired_batch = batch_repo.save(
            StockBatch(
                id=None,
                product_id=prod_id,
                zone_id=z1_id,
                batch_code="LOT-EXP",
                quantity=40.0,
                expires_at=past_dt,
            )
        )
        assert expired_batch.id is not None

        with pytest.raises(ExpiredBatchError):
            service.record_inbound(expired_batch.id, 10.0)

        with pytest.raises(ExpiredBatchError):
            service.record_outbound(expired_batch.id, 5.0)

        with pytest.raises(ExpiredBatchError):
            service.transfer_batch(expired_batch.id, target_zone_id=z2_id, quantity=5.0)

        with pytest.raises(ExpiredBatchError):
            service.adjust_batch(expired_batch.id, -2.0, reason="Contr?le lot expir?")
