from __future__ import annotations

from pathlib import Path

import pytest

from n_logi_pro.domain.exceptions import (
    CapacityExceededError,
    IncompatibleZoneError,
    InsufficientStockError,
)
from n_logi_pro.domain.models import MovementType, Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def _build_service(tmp_path: Path, db_name: str = "service.db"):
    db_file = str(tmp_path / db_name)
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="Depot Principal", location="Medea"))
    zone_fert = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-FERT",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=500.0,
        )
    )
    zone_seed = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SEED",
            compatible_product_types=["seed"],
            max_capacity_kg=200.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-15", name="Engrais NPK", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=zone_fert.id, batch_code="L-100", quantity=100.0)
    )
    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, batch, zone_fert, zone_seed


class TestStockService:
    def test_inbound_updates_quantity_and_records_movement(self, tmp_path: Path) -> None:
        service, batch, zone_fert, _ = _build_service(tmp_path, "inbound.db")
        updated_batch, movement = service.record_inbound(batch.id, 50.0, target_zone_id=zone_fert.id)

        assert updated_batch.quantity == 150.0
        assert movement.movement_type == MovementType.INBOUND
        assert movement.quantity == 50.0
        assert movement.target_zone_id == zone_fert.id

    def test_outbound_raises_when_stock_insufficient(self, tmp_path: Path) -> None:
        service, batch, _, _ = _build_service(tmp_path, "outbound.db")
        with pytest.raises(InsufficientStockError):
            service.record_outbound(batch.id, 150.0)

    def test_transfer_checks_compatibility_and_capacity(self, tmp_path: Path) -> None:
        service, batch, _, zone_seed = _build_service(tmp_path, "transfer_compat.db")
        with pytest.raises(IncompatibleZoneError):
            service.transfer_batch(batch.id, target_zone_id=zone_seed.id)

        service_cap, batch_cap, zone_fert_cap, _ = _build_service(tmp_path, "transfer_cap.db")
        with pytest.raises(CapacityExceededError):
            service_cap.record_inbound(
                batch_cap.id,
                450.0,
                target_zone_id=zone_fert_cap.id,
                current_zone_load_kg=100.0,
            )

    def test_adjust_batch_positive_and_negative(self, tmp_path: Path) -> None:
        service, batch, _, _ = _build_service(tmp_path, "adjust.db")
        adjusted, mvt = service.adjust_batch(batch.id, -20.0, reason="Casse sac")
        assert adjusted.quantity == 80.0
        assert mvt.movement_type == MovementType.ADJUSTMENT
        assert mvt.quantity == -20.0
