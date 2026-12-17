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


def _setup_summary_env(tmp_path: Path):
    db_file = str(tmp_path / "summary.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh_main = wh_repo.save(Warehouse(id=None, name="D?p?t Mitidja", location="Blida"))
    wh_other = wh_repo.save(Warehouse(id=None, name="D?p?t Secondaire", location="M?d?a"))

    z_fert = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh_main.id,
            code="Z-FERT",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=500.0,
        )
    )
    z_agro = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh_main.id,
            code="Z-AGRO",
            compatible_product_types=["agro"],
            max_capacity_kg=200.0,
        )
    )
    z_other = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh_other.id,
            code="Z-EXT",
            compatible_product_types=["agro"],
            max_capacity_kg=500.0,
        )
    )

    p_fert = prod_repo.save(
        Product(id=None, sku="NPK-15", name="Engrais NPK", product_type="fertilizer", unit="kg")
    )
    p_agro = prod_repo.save(
        Product(id=None, sku="PHY-01", name="Produit Phyto", product_type="agro", unit="L")
    )

    now = datetime.now(timezone.utc)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_fert.id,
            zone_id=z_fert.id,
            batch_code="F-01",
            quantity=150.0,
            expires_at=now + timedelta(days=60),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_agro.id,
            zone_id=z_agro.id,
            batch_code="A-EXP",
            quantity=25.0,
            expires_at=now - timedelta(days=2),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_agro.id,
            zone_id=z_agro.id,
            batch_code="A-SOON",
            quantity=35.0,
            expires_at=now + timedelta(days=4),
        )
    )
    # Lot dans un autre entrep?t : ne doit pas appara?tre dans wh_main
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_agro.id,
            zone_id=z_other.id,
            batch_code="EXT-EXP",
            quantity=90.0,
            expires_at=now - timedelta(days=1),
        )
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, wh_main.id, z_fert.code, z_agro.code


class TestWarehouseInventorySummary:
    def test_summary_aggregates_zones_loads_and_expiring_batches(self, tmp_path: Path) -> None:
        service, wh_main_id, z_fert_code, z_agro_code = _setup_summary_env(tmp_path)
        summary = service.get_warehouse_inventory_summary(wh_main_id, within_days=7)

        assert summary["warehouse_id"] == wh_main_id
        assert summary["total_load_kg"] == pytest.approx(210.0)
        assert summary["total_capacity_kg"] == pytest.approx(700.0)
        assert summary["expired_or_expiring_batch_count"] == 2

        zones_by_code = {z["code"]: z for z in summary["zones"]}
        assert zones_by_code[z_fert_code]["used_load_kg"] == pytest.approx(150.0)
        assert zones_by_code[z_fert_code]["remaining_capacity_kg"] == pytest.approx(350.0)
        assert zones_by_code[z_fert_code]["batch_count"] == 1

        assert zones_by_code[z_agro_code]["used_load_kg"] == pytest.approx(60.0)
        assert zones_by_code[z_agro_code]["remaining_capacity_kg"] == pytest.approx(140.0)
        assert zones_by_code[z_agro_code]["batch_count"] == 2

        alert_codes = [b["batch_code"] for b in summary["expired_or_expiring_batches"]]
        assert alert_codes == ["A-EXP", "A-SOON"]
        assert summary["expired_or_expiring_batches"][0]["is_expired"] is True
        assert summary["expired_or_expiring_batches"][1]["is_expired"] is False

    def test_summary_raises_for_unknown_warehouse_or_negative_days(self, tmp_path: Path) -> None:
        service, wh_main_id, _, _ = _setup_summary_env(tmp_path)
        with pytest.raises(ValueError):
            service.get_warehouse_inventory_summary(999999)
        with pytest.raises(ValueError):
            service.get_warehouse_inventory_summary(wh_main_id, within_days=-1)
