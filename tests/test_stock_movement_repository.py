from __future__ import annotations

from pathlib import Path

from n_logi_pro.domain.models import MovementType, Product, StockBatch, StockMovement, StorageZone, Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def _setup_batch(tmp_path: Path) -> tuple[str, int]:
    db_file = str(tmp_path / "movements.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    wh = wh_repo.save(Warehouse(id=None, name="WH Mvt", location="Medea"))
    zone_repo = StorageZoneRepositoryImpl(db_file)
    z1 = zone_repo.save(StorageZone(id=None, warehouse_id=wh.id, code="Z-SRC"))
    z2 = zone_repo.save(StorageZone(id=None, warehouse_id=wh.id, code="Z-DST"))
    prod_repo = ProductRepositoryImpl(db_file)
    prod = prod_repo.save(Product(id=None, sku="SKU-M1", name="Produit Mvt", product_type="agro"))
    batch_repo = StockBatchRepositoryImpl(db_file)
    batch = batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z1.id, batch_code="LOT-MVT-1", quantity=200.0)
    )
    assert wh.id is not None and z1.id is not None and z2.id is not None and batch.id is not None
    return db_file, batch.id


class TestStockMovementRepository:
    def test_create_movement(self, tmp_path: Path) -> None:
        db_file, batch_id = _setup_batch(tmp_path)
        repo = StockMovementRepositoryImpl(db_file)
        mvt = StockMovement(
            id=None,
            batch_id=batch_id,
            movement_type=MovementType.INBOUND,
            quantity=120.0,
            target_zone_id=1,
            reason="Reception fournisseur",
        )
        saved = repo.save(mvt)

        assert saved.id is not None
        assert saved.movement_type == MovementType.INBOUND
        assert saved.quantity == 120.0

    def test_movement_types(self, tmp_path: Path) -> None:
        db_file, batch_id = _setup_batch(tmp_path)
        repo = StockMovementRepositoryImpl(db_file)

        for m_type in MovementType:
            saved = repo.save(
                StockMovement(
                    id=None,
                    batch_id=batch_id,
                    movement_type=m_type,
                    quantity=15.0,
                    source_zone_id=1 if m_type in (MovementType.OUTBOUND, MovementType.TRANSFER) else None,
                    target_zone_id=2 if m_type in (MovementType.INBOUND, MovementType.TRANSFER) else None,
                )
            )
            assert saved.id is not None
            fetched = repo.get_by_id(saved.id)
            assert fetched is not None
            assert fetched.movement_type == m_type

    def test_delete_movement(self, tmp_path: Path) -> None:
        db_file, batch_id = _setup_batch(tmp_path)
        repo = StockMovementRepositoryImpl(db_file)
        saved = repo.save(
            StockMovement(
                id=None,
                batch_id=batch_id,
                movement_type=MovementType.ADJUSTMENT,
                quantity=-5.0,
                reason="Inventaire",
            )
        )
        assert saved.id is not None
        assert repo.delete(saved.id) is True
        assert repo.get_by_id(saved.id) is None
