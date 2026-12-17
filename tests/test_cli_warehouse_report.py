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


def test_cli_warehouse_report_text_and_json(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_warehouse_report.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Rapport Complet", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-RPT-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="DAP-RPT", name="DAP Rapport", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-EXP-SOON",
            quantity=120.0,
            reserved_quantity=30.0,
            expires_at=now_utc + timedelta(days=5),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-LATER",
            quantity=80.0,
            reserved_quantity=10.0,
            expires_at=now_utc + timedelta(days=60),
        )
    )

    assert wh.id is not None
    engine.dispose()

    res_txt = runner.invoke(
        app,
        ["warehouse-report", "--db", db_str, "--warehouse-id", str(wh.id), "--within-days", "10"],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert len(res_txt.output.strip()) > 0

    res_json = runner.invoke(
        app,
        [
            "warehouse-report",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--within-days",
            "10",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    payload = json.loads(res_json.output)
    assert isinstance(payload, dict)
    assert len(payload) > 0
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "Z-RPT-1" in dumped or "D?p?t Rapport Complet" in dumped

    missing_res = runner.invoke(app, ["warehouse-report", "--db", db_str, "--warehouse-id", "999999"])
    assert missing_res.exit_code != 0
