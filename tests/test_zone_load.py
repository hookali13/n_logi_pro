from __future__ import annotations

from pathlib import Path

import pytest

from n_logi_pro.domain.exceptions import CapacityExceededError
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


def _setup_zone_env(tmp_path: Path):
    db_file = str(tmp_path / "zone_load.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Charge", location="M?d?a"))
    z_small = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SMALL",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=200.0,
        )
    )
    z_target = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-TARGET",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=150.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-10", name="Engrais NPK", product_type="fertilizer", unit="kg")
    )
    b1 = batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z_small.id, batch_code="L-1", quantity=120.0)
    )
    b2 = batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z_small.id, batch_code="L-2", quantity=50.0)
    )
    b_target = batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z_target.id, batch_code="L-3", quantity=110.0)
    )
    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, batch_repo, z_small, z_target, b1, b2, b_target


class TestZoneLoad:
    def test_list_by_zone_and_get_zone_load_kg(self, tmp_path: Path) -> None:
        _, batch_repo, z_small, _, _, _, _ = _setup_zone_env(tmp_path)
        batches = batch_repo.list_by_zone(z_small.id)
        assert len(batches) == 2
        assert batch_repo.get_zone_load_kg(z_small.id) == pytest.approx(170.0)

    def test_inbound_uses_automatic_zone_load_and_blocks_overflow(self, tmp_path: Path) -> None:
        service, _, z_small, _, b1, _, _ = _setup_zone_env(tmp_path)
        # Charge actuelle de z_small = 170 kg, max = 200 kg -> +20 kg passe, +40 kg ?choue
        updated, _ = service.record_inbound(b1.id, 20.0, target_zone_id=z_small.id)
        assert updated.quantity == pytest.approx(140.0)

        with pytest.raises(CapacityExceededError):
            service.record_inbound(b1.id, 40.0, target_zone_id=z_small.id)

    def test_transfer_uses_automatic_target_zone_load(self, tmp_path: Path) -> None:
        service, _, _, z_target, b1, _, _ = _setup_zone_env(tmp_path)
        # z_target a d?j? 110 kg sur 150 kg max -> transf?rer 60 kg de b1 (120 kg) doit d?passer la capacit?
        with pytest.raises(CapacityExceededError):
            service.transfer_batch(b1.id, target_zone_id=z_target.id, quantity=60.0)

        # Transf?rer 30 kg passe (110 + 30 = 140 <= 150)
        moved, mvt = service.transfer_batch(b1.id, target_zone_id=z_target.id, quantity=30.0)
        assert moved.zone_id == z_target.id
        assert mvt.quantity == pytest.approx(30.0)
        assert service.get_zone_load_kg(z_target.id) == pytest.approx(140.0)
