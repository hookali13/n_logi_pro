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


def _setup_total_stock_env(tmp_path: Path):
    db_file = str(tmp_path / "total_stock.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Cumul", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-1",
            compatible_product_types=["fertilizer", "agro"],
            max_capacity_kg=5000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-2",
            compatible_product_types=["fertilizer", "agro"],
            max_capacity_kg=5000.0,
        )
    )

    p_multi = prod_repo.save(
        Product(id=None, sku="NPK-15-15-15", name="Engrais Complet", product_type="fertilizer", unit="kg")
    )
    p_unused = prod_repo.save(
        Product(id=None, sku="SUL-K", name="Sulfate de Potasse", product_type="fertilizer", unit="kg")
    )
    p_expiry = prod_repo.save(
        Product(id=None, sku="BIO-01", name="Biostimulant", product_type="agro", unit="L")
    )

    now = datetime.now(timezone.utc)
    batch_repo.save(
        StockBatch(id=None, product_id=p_multi.id, zone_id=z1.id, batch_code="C-01", quantity=120.0)
    )
    batch_repo.save(
        StockBatch(id=None, product_id=p_multi.id, zone_id=z2.id, batch_code="C-02", quantity=80.0)
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_expiry.id,
            zone_id=z1.id,
            batch_code="EXP-VALID",
            quantity=45.0,
            expires_at=now + timedelta(days=20),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_expiry.id,
            zone_id=z2.id,
            batch_code="EXP-OLD",
            quantity=30.0,
            expires_at=now - timedelta(days=3),
        )
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, p_multi.id, p_unused.id, p_expiry.id


class TestTotalStockByProduct:
    def test_total_stock_across_multiple_zones(self, tmp_path: Path) -> None:
        service, p_multi_id, _, _ = _setup_total_stock_env(tmp_path)
        assert service.get_total_stock_by_product(p_multi_id) == pytest.approx(200.0)

    def test_total_stock_zero_when_no_batches(self, tmp_path: Path) -> None:
        service, _, p_unused_id, _ = _setup_total_stock_env(tmp_path)
        assert service.get_total_stock_by_product(p_unused_id) == pytest.approx(0.0)

    def test_total_stock_with_and_without_expired_batches(self, tmp_path: Path) -> None:
        service, _, _, p_expiry_id = _setup_total_stock_env(tmp_path)
        assert service.get_total_stock_by_product(p_expiry_id, exclude_expired=False) == pytest.approx(75.0)
        assert service.get_total_stock_by_product(p_expiry_id, exclude_expired=True) == pytest.approx(45.0)

    def test_total_stock_raises_for_unknown_product(self, tmp_path: Path) -> None:
        service, _, _, _ = _setup_total_stock_env(tmp_path)
        with pytest.raises(ValueError):
            service.get_total_stock_by_product(999999)
