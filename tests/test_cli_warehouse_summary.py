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


def test_cli_warehouse_summary_capacity_and_economics(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_wh_summary.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Synth?se", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SUM-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SUM-2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-SUM-01", name="NPK Synth?se", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)

    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-SUM-1",
            quantity=300.0,
            reserved_quantity=50.0,
            expires_at=exp,
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-SUM-2",
            quantity=450.0,
            reserved_quantity=100.0,
            expires_at=exp,
        )
    )
    assert wh.id is not None
    engine.dispose()

    res = runner.invoke(
        app,
        [
            "warehouse-summary",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--unit-price",
            "120.0",
            "--currency",
            "DZD",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert int(data["warehouse_count"]) == 1

    item = data["warehouses"][0]
    cap = item["capacity"]
    eco = item["economics"]
    assert float(cap["total_capacity_kg"]) == pytest.approx(1500.0)
    assert float(cap["current_load_kg"]) == pytest.approx(750.0)
    assert float(cap["occupancy_pct"]) == pytest.approx(50.0)
    assert float(eco["total_value"]) == pytest.approx(90000.0)
    assert float(eco["reserved_value"]) == pytest.approx(18000.0)
    assert float(eco["available_value"]) == pytest.approx(72000.0)

    res_txt = runner.invoke(
        app,
        ["warehouse-summary", "--db", db_str, "--warehouse-id", str(wh.id)],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "D?p?t Synth?se" in res_txt.output
