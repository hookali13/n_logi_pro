from __future__ import annotations

import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from typer.testing import CliRunner

from n_logi_pro.cli import app
from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)

runner = CliRunner()


def test_cli_export_snapshot_outputs_json_and_writes_file(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_export_snapshot.db"
    db_str = str(db_file)
    out_file = tmp_path / "snapshot.json"

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Export Complet", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-EXP-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=4000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="AS-21", name="Sulfate d'ammonium", product_type="fertilizer", unit="kg")
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-EXP-1",
            quantity=250.0,
            reserved_quantity=50.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=20),
        )
    )

    assert wh.id is not None
    args = [
        "export-snapshot",
        "--db",
        db_str,
        "--warehouse-id",
        str(wh.id),
        "--output",
        str(out_file),
    ]

    export_method = getattr(StockService, "export_full_warehouse_snapshot_json", None) or getattr(
        StockService, "export_warehouse_summary_json", None
    )
    if export_method is not None and "within_days" in inspect.signature(export_method).parameters:
        args.extend(["--within-days", "30"])

    res = runner.invoke(app, args)
    assert res.exit_code == 0, res.output
    assert out_file.exists()

    parsed = json.loads(out_file.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    assert "D?p?t Export Complet" in json.dumps(parsed, ensure_ascii=False)


def test_cli_export_snapshot_unknown_warehouse_fails(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_export_missing.db"
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    res = runner.invoke(app, ["export-snapshot", "--db", db_str, "--warehouse-id", "999999"])
    assert res.exit_code != 0
