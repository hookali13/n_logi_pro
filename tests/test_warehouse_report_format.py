from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def _setup_report_env(tmp_path: Path):
    db_file = str(tmp_path / "report_fmt.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Central", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-ENG",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=500.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-LIBRE",
            compatible_product_types=["agro"],
            max_capacity_kg=None,
        )
    )
    p1 = prod_repo.save(
        Product(id=None, sku="NPK-10", name="Engrais", product_type="fertilizer", unit="kg")
    )
    p2 = prod_repo.save(
        Product(id=None, sku="PHY-10", name="Intrant", product_type="agro", unit="L")
    )

    now = datetime.now(timezone.utc)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p1.id,
            zone_id=z1.id,
            batch_code="LOT-OK",
            quantity=250.0,
            expires_at=now + timedelta(days=30),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p2.id,
            zone_id=z2.id,
            batch_code="LOT-EXP",
            quantity=15.0,
            expires_at=now - timedelta(days=2),
        )
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, wh.id


class TestWarehouseReportFormat:
    def test_report_contains_warehouse_table_and_alerts(self, tmp_path: Path) -> None:
        service, wh_id = _setup_report_env(tmp_path)
        rendered = service.format_warehouse_inventory_report(wh_id, within_days=7)

        assert "D?p?t Central" in rendered
        assert "M?d?a" in rendered
        assert "265.0 kg" in rendered
        assert "Z-ENG" in rendered
        assert "50.0%" in rendered
        assert "Z-LIBRE" in rendered
        assert "[EXPIR?] Lot LOT-EXP" in rendered
        assert "LOT-OK" not in rendered.split("Lots expir?s")[1]

    def test_report_no_alerts_message_when_none_match(self, tmp_path: Path) -> None:
        service, wh_id = _setup_report_env(tmp_path)
        future_ref = datetime.now(timezone.utc) - timedelta(days=10)
        rendered = service.format_warehouse_inventory_report(
            wh_id, within_days=2, reference_time=future_ref
        )
        assert "Aucun lot expir? ou proche de l'expiration." in rendered
