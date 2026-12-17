from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def _setup_split_env(tmp_path: Path):
    db_file = str(tmp_path / "split_transfer.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Fractionnement", location="M?d?a"))
    z_src = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SRC",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    z_dst = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-DST",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-18", name="Engrais NPK 18", product_type="fertilizer", unit="kg")
    )
    exp_dt = datetime.now(timezone.utc) + timedelta(days=45)
    src_batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_src.id,
            batch_code="LOT-SPLIT-01",
            quantity=150.0,
            expires_at=exp_dt,
        )
    )
    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, batch_repo, prod.id, z_src.id, z_dst.id, src_batch, exp_dt


class TestBatchSplitTransfer:
    def test_partial_transfer_creates_new_batch_in_target_zone(self, tmp_path: Path) -> None:
        service, batch_repo, _, z_src_id, z_dst_id, src_batch, exp_dt = _setup_split_env(tmp_path)

        target_batch, mvt = service.transfer_batch(
            src_batch.id,
            target_zone_id=z_dst_id,
            quantity=40.0,
            reason="Fractionnement vers zone B",
        )

        reloaded_src = batch_repo.get_by_id(src_batch.id)
        assert reloaded_src is not None
        assert reloaded_src.zone_id == z_src_id
        assert reloaded_src.quantity == 110.0

        assert target_batch.id != src_batch.id
        assert target_batch.zone_id == z_dst_id
        assert target_batch.batch_code == "LOT-SPLIT-01"
        assert target_batch.quantity == 40.0
        assert target_batch.expires_at is not None
        assert abs((target_batch.expires_at - exp_dt).total_seconds()) < 1.0

        assert mvt.movement_type == MovementType.TRANSFER
        assert mvt.batch_id == target_batch.id
        assert mvt.quantity == 40.0
        assert mvt.source_zone_id == z_src_id
        assert mvt.target_zone_id == z_dst_id

    def test_partial_transfer_merges_into_existing_matching_batch_in_target_zone(
        self, tmp_path: Path
    ) -> None:
        service, batch_repo, prod_id, z_src_id, z_dst_id, src_batch, exp_dt = _setup_split_env(
            tmp_path
        )
        existing_dst = batch_repo.save(
            StockBatch(
                id=None,
                product_id=prod_id,
                zone_id=z_dst_id,
                batch_code="LOT-SPLIT-01",
                quantity=25.0,
                expires_at=exp_dt,
            )
        )

        merged_batch, _ = service.transfer_batch(
            src_batch.id,
            target_zone_id=z_dst_id,
            quantity=35.0,
            reason="Compl?ment lot zone B",
        )

        reloaded_src = batch_repo.get_by_id(src_batch.id)
        assert reloaded_src is not None
        assert reloaded_src.quantity == 115.0

        assert merged_batch.id == existing_dst.id
        assert merged_batch.quantity == 60.0
        assert service.get_zone_load_kg(z_src_id) == 115.0
        assert service.get_zone_load_kg(z_dst_id) == 60.0
