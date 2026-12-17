from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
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


def test_cli_export_warehouse_snapshot_writes_complete_json(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_wh_snapshot.db"
    db_str = str(db_file)
    out_json = tmp_path / "snapshot_wh.json"

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Snapshot CLI", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SNAP-CLI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=4000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="UREE-SNAP", name="Ur?e Snapshot", product_type="fertilizer", unit="kg")
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-SNAP-CLI-1",
            quantity=150.0,
            reserved_quantity=25.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=20),
        )
    )

    assert wh.id is not None
    engine.dispose()

    res = runner.invoke(
        app,
        [
            "export-snapshot",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--within-days",
            "30",
            "--output",
            str(out_json),
        ],
    )
    assert res.exit_code == 0, res.output
    assert out_json.exists()

    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert int(data["warehouse_id"]) == int(wh.id)
    assert data["warehouse_name"] == "D?p?t Snapshot CLI"
    assert float(data["total_capacity_kg"]) == pytest.approx(4000.0)
    assert float(data["total_load_kg"]) == pytest.approx(150.0)
    assert len(data["zones"]) == 1
    assert data["zones"][0]["code"] == "Z-SNAP-CLI-1"

    missing_res = runner.invoke(
        app,
        ["export-snapshot", "--db", db_str, "--warehouse-id", "999999"],
    )
    assert missing_res.exit_code != 0
