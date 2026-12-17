from __future__ import annotations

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


def _setup_product_batches_env(tmp_path: Path):
    db_file = str(tmp_path / "by_product.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Produits", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-A",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-B",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    p_target = prod_repo.save(
        Product(id=None, sku="UREA-46", name="Ur?e 46%", product_type="fertilizer", unit="kg")
    )
    p_other = prod_repo.save(
        Product(id=None, sku="KCL-60", name="Chlorure de Potassium", product_type="fertilizer", unit="kg")
    )
    p_empty = prod_repo.save(
        Product(id=None, sku="MAP-12", name="Engrais MAP", product_type="fertilizer", unit="kg")
    )

    b1 = batch_repo.save(
        StockBatch(id=None, product_id=p_target.id, zone_id=z1.id, batch_code="UR-01", quantity=100.0)
    )
    b2 = batch_repo.save(
        StockBatch(id=None, product_id=p_target.id, zone_id=z2.id, batch_code="UR-02", quantity=60.0)
    )
    batch_repo.save(
        StockBatch(id=None, product_id=p_other.id, zone_id=z1.id, batch_code="KCL-01", quantity=80.0)
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, batch_repo, p_target.id, p_empty.id, [b1.batch_code, b2.batch_code]


class TestBatchesByProduct:
    def test_list_batches_for_existing_product(self, tmp_path: Path) -> None:
        service, batch_repo, target_prod_id, _, expected_codes = _setup_product_batches_env(tmp_path)

        repo_batches = batch_repo.list_by_product(target_prod_id)
        svc_batches = service.list_batches_by_product(target_prod_id)

        assert [b.batch_code for b in repo_batches] == expected_codes
        assert [b.batch_code for b in svc_batches] == expected_codes
        assert sum(b.quantity for b in svc_batches) == pytest.approx(160.0)

    def test_list_batches_empty_for_product_without_batches(self, tmp_path: Path) -> None:
        service, batch_repo, _, empty_prod_id, _ = _setup_product_batches_env(tmp_path)

        assert batch_repo.list_by_product(empty_prod_id) == []
        assert service.list_batches_by_product(empty_prod_id) == []

    def test_list_batches_raises_for_unknown_product(self, tmp_path: Path) -> None:
        service, _, _, _, _ = _setup_product_batches_env(tmp_path)
        with pytest.raises(ValueError):
            service.list_batches_by_product(999999)
