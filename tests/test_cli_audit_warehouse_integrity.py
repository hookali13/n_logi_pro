from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from typer.testing import CliRunner

from n_logi_pro.cli import app
from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)

runner = CliRunner()


def test_cli_audit_warehouse_integrity_healthy_and_anomalies(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_audit_integrity.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh_ok = wh_repo.save(Warehouse(id=None, name="D?p?t Sain", location="M?d?a"))
    z_ok = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh_ok.id,
            code="Z-OK",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-AUD", name="NPK Audit", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_ok.id,
            batch_code="LOT-OK-1",
            quantity=300.0,
            reserved_quantity=50.0,
            expires_at=exp,
        )
    )

    wh_bad = wh_repo.save(Warehouse(id=None, name="D?p?t Anomalies", location="Blida"))
    z_bad = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh_bad.id,
            code="Z-OVER",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=200.0,
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_bad.id,
            batch_code="LOT-BAD-RES",
            quantity=250.0,
            reserved_quantity=300.0,
            expires_at=exp,
        )
    )

    assert wh_ok.id is not None and wh_bad.id is not None
    engine.dispose()

    res_ok = runner.invoke(
        app,
        ["audit-warehouse-integrity", "--db", db_str, "--warehouse-id", str(wh_ok.id), "--json"],
    )
    assert res_ok.exit_code == 0, res_ok.output
    data_ok = json.loads(res_ok.output)
    assert data_ok["healthy"] is True
    assert int(data_ok["total_issues"]) == 0

    res_bad = runner.invoke(
        app,
        ["audit-warehouse-integrity", "--db", db_str, "--warehouse-id", str(wh_bad.id), "--json"],
    )
    assert res_bad.exit_code == 1
    data_bad = json.loads(res_bad.output)
    assert data_bad["healthy"] is False
    assert int(data_bad["reservation_issues_count"]) >= 1
    assert int(data_bad["capacity_issues_count"]) >= 1
