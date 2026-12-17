from __future__ import annotations

from pathlib import Path

from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def _setup_parents(tmp_path: Path) -> tuple[str, int, int]:
    db_file = str(tmp_path / "batches.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    wh = wh_repo.save(Warehouse(id=None, name="WH Batch", location="Medea"))
    zone_repo = StorageZoneRepositoryImpl(db_file)
    zone = zone_repo.save(StorageZone(id=None, warehouse_id=wh.id, code="Z1"))
    prod_repo = ProductRepositoryImpl(db_file)
    prod = prod_repo.save(Product(id=None, sku="SKU-B1", name="Produit Lot", product_type="fertilizer"))
    assert wh.id is not None and zone.id is not None and prod.id is not None
    return db_file, prod.id, zone.id


class TestStockBatchRepository:
    def test_create_batch(self, tmp_path: Path) -> None:
        db_file, prod_id, zone_id = _setup_parents(tmp_path)
        repo = StockBatchRepositoryImpl(db_file)
        batch = StockBatch(
            id=None,
            product_id=prod_id,
            zone_id=zone_id,
            batch_code="LOT-2026-01",
            quantity=250.0,
        )
        saved = repo.save(batch)

        assert saved.id is not None
        assert saved.batch_code == "LOT-2026-01"
        assert saved.quantity == 250.0

    def test_batch_quantity_update(self, tmp_path: Path) -> None:
        db_file, prod_id, zone_id = _setup_parents(tmp_path)
        repo = StockBatchRepositoryImpl(db_file)
        batch = repo.save(
            StockBatch(id=None, product_id=prod_id, zone_id=zone_id, batch_code="LOT-2026-02", quantity=100.0)
        )
        assert batch.id is not None
        batch.quantity = 75.5
        repo.save(batch)

        fetched = repo.get_by_id(batch.id)
        assert fetched is not None
        assert fetched.quantity == 75.5

    def test_delete_batch(self, tmp_path: Path) -> None:
        db_file, prod_id, zone_id = _setup_parents(tmp_path)
        repo = StockBatchRepositoryImpl(db_file)
        batch = repo.save(
            StockBatch(id=None, product_id=prod_id, zone_id=zone_id, batch_code="LOT-DEL", quantity=10.0)
        )
        assert batch.id is not None
        assert repo.delete(batch.id) is True
        assert repo.get_by_id(batch.id) is None
