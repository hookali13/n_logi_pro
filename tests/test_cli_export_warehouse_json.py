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


def test_cli_export_warehouse_json_stdout_and_file(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_export_warehouse.db"
    out_file = tmp_path / "exports" / "wh1_state.json"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh1 = wh_repo.save(Warehouse(id=None, name="D?p?t Export 1", location="M?d?a"))
    wh2 = wh_repo.save(Warehouse(id=None, name="D?p?t Export 2", location="Blida"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh1.id,
            code="Z-EXP-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh2.id,
            code="Z-EXP-2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-EXP", name="NPK Export", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)

    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-EXP-1",
            quantity=400.0,
            reserved_quantity=75.0,
            expires_at=exp,
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-EXP-2",
            quantity=900.0,
            reserved_quantity=100.0,
            expires_at=exp,
        )
    )

    assert wh1.id is not None and wh2.id is not None
    engine.dispose()

    res = runner.invoke(
        app,
        [
            "export-warehouse-json",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh1.id),
            "--output",
            str(out_file),
        ],
    )
    assert res.exit_code == 0, res.output
    assert out_file.exists()

    stdout_data = json.loads(res.output)
    file_data = json.loads(out_file.read_text(encoding="utf-8"))
    assert stdout_data == file_data

    assert int(file_data["warehouse"]["warehouse_id"]) == int(wh1.id)
    assert file_data["warehouse"]["name"] == "D?p?t Export 1"
    assert int(file_data["summary"]["zone_count"]) == 1
    assert int(file_data["summary"]["batch_count"]) == 1
    assert float(file_data["summary"]["total_capacity_kg"]) == pytest.approx(2500.0)
    assert float(file_data["summary"]["total_load_kg"]) == pytest.approx(400.0)
    assert float(file_data["summary"]["remaining_capacity_kg"]) == pytest.approx(2100.0)
    assert float(file_data["summary"]["total_reserved_quantity"]) == pytest.approx(75.0)
    assert float(file_data["summary"]["total_available_quantity"]) == pytest.approx(325.0)

    missing_res = runner.invoke(
        app,
        ["export-warehouse-json", "--db", db_str, "--warehouse-id", "999999"],
    )
    assert missing_res.exit_code != 0
