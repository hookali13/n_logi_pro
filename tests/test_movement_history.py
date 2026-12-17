from __future__ import annotations

from pathlib import Path

import pytest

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


def _setup_history_env(tmp_path: Path):
    db_file = str(tmp_path / "history.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Historique", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-HIST",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-20", name="Engrais NPK 20", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=zone.id, batch_code="LOT-HIST-01", quantity=100.0)
    )
    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, mvt_repo, batch, zone


class TestMovementHistory:
    def test_empty_history_for_new_batch(self, tmp_path: Path) -> None:
        service, _, batch, _ = _setup_history_env(tmp_path)
        history = service.get_batch_movement_history(batch.id)
        assert history == []

    def test_history_tracks_chronological_movements(self, tmp_path: Path) -> None:
        service, mvt_repo, batch, zone = _setup_history_env(tmp_path)
        service.record_inbound(batch.id, 50.0, target_zone_id=zone.id, reason="R?ception")
        service.adjust_batch(batch.id, -10.0, reason="Correction")
        service.record_outbound(batch.id, 25.0, reason="Exp?dition")

        repo_items = mvt_repo.list_by_batch(batch.id)
        service_items = service.get_batch_movement_history(batch.id)

        assert len(repo_items) == 3
        assert [m.movement_type for m in service_items] == [
            MovementType.INBOUND,
            MovementType.ADJUSTMENT,
            MovementType.OUTBOUND,
        ]
        assert [m.quantity for m in service_items] == [50.0, -10.0, 25.0]

    def test_filter_history_by_movement_type(self, tmp_path: Path) -> None:
        service, mvt_repo, batch, zone = _setup_history_env(tmp_path)
        service.record_inbound(batch.id, 40.0, target_zone_id=zone.id, reason="Entr?e 1")
        service.record_inbound(batch.id, 15.0, target_zone_id=zone.id, reason="Entr?e 2")
        service.record_outbound(batch.id, 20.0, reason="Sortie 1")

        repo_inbounds = mvt_repo.list_by_batch(batch.id, movement_type=MovementType.INBOUND)
        svc_inbounds = service.get_batch_movement_history(batch.id, movement_type=MovementType.INBOUND)
        svc_outbounds = service.get_batch_movement_history(batch.id, movement_type=MovementType.OUTBOUND)
        svc_transfers = service.get_batch_movement_history(batch.id, movement_type=MovementType.TRANSFER)

        assert len(repo_inbounds) == 2
        assert [m.quantity for m in svc_inbounds] == [40.0, 15.0]
        assert [m.quantity for m in svc_outbounds] == [20.0]
        assert svc_transfers == []

    def test_history_raises_for_unknown_batch(self, tmp_path: Path) -> None:
        service, _, _, _ = _setup_history_env(tmp_path)
        with pytest.raises(ValueError):
            service.get_batch_movement_history(999999)
