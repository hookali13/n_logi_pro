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


def _setup_low_stock_env(tmp_path: Path):
    db_file = str(tmp_path / "low_stock.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Alertes", location="M?d?a"))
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

    p_low = prod_repo.save(
        Product(id=None, sku="UREE-46", name="Ur?e 46%", product_type="fertilizer", unit="kg")
    )
    p_ok = prod_repo.save(
        Product(id=None, sku="MAP-12", name="Engrais MAP", product_type="fertilizer", unit="kg")
    )
    p_empty = prod_repo.save(
        Product(id=None, sku="SOUF-01", name="Soufre Micronis?", product_type="agro", unit="kg")
    )

    now = datetime.now(timezone.utc)
    # p_low : 120 kg valides dont 50 kg r?serv?s -> 70 kg disponibles, plus 40 kg expir?s ignor?s
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_low.id,
            zone_id=z1.id,
            batch_code="U-Z1",
            quantity=120.0,
            reserved_quantity=50.0,
            expires_at=now + timedelta(days=30),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_low.id,
            zone_id=z2.id,
            batch_code="U-EXP",
            quantity=40.0,
            expires_at=now - timedelta(days=5),
        )
    )
    # p_ok : 300 kg disponibles sur Z-1
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p_ok.id,
            zone_id=z1.id,
            batch_code="M-Z1",
            quantity=300.0,
            expires_at=now + timedelta(days=45),
        )
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, z1.id, z2.id, p_low.id, p_ok.id, p_empty.id


class TestLowStockAlerts:
    def test_alerts_respect_thresholds_reservations_and_expiry(self, tmp_path: Path) -> None:
        service, _, _, p_low_id, p_ok_id, p_empty_id = _setup_low_stock_env(tmp_path)
        alerts = service.check_low_stock_alerts(
            reorder_thresholds={p_low_id: 100.0, p_ok_id: 150.0},
            default_threshold=25.0,
        )

        by_pid = {int(a["product_id"]): a for a in alerts}
        assert p_ok_id not in by_pid

        assert by_pid[p_low_id]["current_stock"] == pytest.approx(70.0)
        assert by_pid[p_low_id]["deficit"] == pytest.approx(30.0)
        assert by_pid[p_low_id]["suggested_reorder_qty"] == pytest.approx(30.0)

        assert by_pid[p_empty_id]["current_stock"] == pytest.approx(0.0)
        assert by_pid[p_empty_id]["deficit"] == pytest.approx(25.0)

    def test_alerts_filtered_by_zone_and_invalid_threshold(self, tmp_path: Path) -> None:
        service, _, z2_id, p_low_id, _, _ = _setup_low_stock_env(tmp_path)
        z2_alerts = service.check_low_stock_alerts(
            reorder_thresholds={p_low_id: 50.0},
            default_threshold=10.0,
            zone_id=z2_id,
        )
        z2_by_pid = {int(a["product_id"]): a for a in z2_alerts}
        assert z2_by_pid[p_low_id]["current_stock"] == pytest.approx(0.0)
        assert z2_by_pid[p_low_id]["deficit"] == pytest.approx(50.0)

        with pytest.raises(ValueError):
            service.check_low_stock_alerts(default_threshold=-1.0)
