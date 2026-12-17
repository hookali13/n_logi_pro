from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from n_logi_pro.domain.exceptions import IncompatibleZoneError, InsufficientStockError
from n_logi_pro.domain.models import MovementType, Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.schemas import (
    AdjustmentMovementCommand,
    InboundMovementCommand,
    OutboundMovementCommand,
    TransferMovementCommand,
)
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def _make_service(tmp_path: Path, name: str):
    db_file = str(tmp_path / f"{name}.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name=f"WH-{name}", location="Mitidja"))
    z_ok = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-OK",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=500.0,
        )
    )
    z_other = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-OTHER",
            compatible_product_types=["seed"],
            max_capacity_kg=500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="UREA-46", name="Ur?e 46%", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z_ok.id, batch_code="LOT-01", quantity=100.0)
    )
    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, batch, z_ok, z_other


class TestStockServiceCommands:
    def test_execute_inbound_and_outbound_commands(self, tmp_path: Path) -> None:
        service, batch, z_ok, _ = _make_service(tmp_path, "io")
        batch, mvt_in = service.execute_inbound(
            InboundMovementCommand(batch_id=batch.id, quantity=40.0, target_zone_id=z_ok.id, reason="Livraison")
        )
        assert batch.quantity == 140.0
        assert mvt_in.movement_type == MovementType.INBOUND

        batch, mvt_out = service.execute_outbound(
            {"batch_id": batch.id, "quantity": 30.0, "reason": "Sortie parcelle"}
        )
        assert batch.quantity == 110.0
        assert mvt_out.movement_type == MovementType.OUTBOUND

    def test_execute_transfer_and_adjustment_commands(self, tmp_path: Path) -> None:
        service, batch, z_ok, z_other = _make_service(tmp_path, "ta")
        with pytest.raises(IncompatibleZoneError):
            service.execute_transfer(
                TransferMovementCommand(batch_id=batch.id, target_zone_id=z_other.id, quantity=20.0)
            )

        batch, mvt_adj = service.execute_adjustment(
            AdjustmentMovementCommand(batch_id=batch.id, delta_quantity=-15.0, reason="Perte manutention")
        )
        assert batch.quantity == 85.0
        assert mvt_adj.movement_type == MovementType.ADJUSTMENT

    def test_command_validation_errors_bubble_up(self, tmp_path: Path) -> None:
        service, batch, _, _ = _make_service(tmp_path, "val")
        with pytest.raises(ValidationError):
            service.execute_inbound({"batch_id": batch.id, "quantity": -5.0})

        with pytest.raises(InsufficientStockError):
            service.execute_outbound(OutboundMovementCommand(batch_id=batch.id, quantity=999.0))
