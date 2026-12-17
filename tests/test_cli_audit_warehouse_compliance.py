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


def test_cli_audit_warehouse_compliance_threshold_and_output(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_audit_wh.db"
    db_str = str(db_file)
    out_file = tmp_path / "audit_report.json"

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Audit CLI", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-AUD-CLI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=100.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-CLI", name="Engrais NPK CLI", product_type="fertilizer", unit="kg")
    )

    now = datetime.now(timezone.utc)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-AUD-CLI-1",
            quantity=75.0,
            reserved_quantity=0.0,
            expires_at=now + timedelta(days=30),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-AUD-CLI-EXP",
            quantity=5.0,
            reserved_quantity=0.0,
            expires_at=now - timedelta(days=2),
        )
    )

    assert wh.id is not None

    res = runner.invoke(
        app,
        [
            "audit-warehouse",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--threshold",
            "0.50",
            "--within-days",
            "7",
            "--json",
            "--output",
            str(out_file),
        ],
    )
    assert res.exit_code == 0, res.output
    assert out_file.exists()

    parsed = json.loads(out_file.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    assert int(parsed["expired_batch_count"]) == 1
    assert len(parsed["saturated_zones"]) == 1

    missing_res = runner.invoke(
        app,
        ["audit-warehouse", "--db", db_str, "--warehouse-id", "999999"],
    )
    assert missing_res.exit_code != 0
