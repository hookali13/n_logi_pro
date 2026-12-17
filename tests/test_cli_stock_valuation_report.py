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


def test_cli_stock_valuation_report_json_and_output(tmp_path: Path) -> None:
    db_file = tmp_path / "valuation.db"
    db_str = str(db_file)
    out_file = tmp_path / "valuation_report.json"

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="Depot Valo", location="Blida"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-VAL-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="UREA-01", name="Uree 46", product_type="fertilizer", unit="kg")
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-VAL-1",
            quantity=200.0,
            reserved_quantity=40.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=60),
        )
    )
    engine.dispose()

    res = runner.invoke(
        app,
        [
            "stock-valuation-report",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--unit-price",
            "85.0",
            "--currency",
            "DZD",
            "--output",
            str(out_file),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert int(data["batch_count"]) == 1
    assert float(data["total_value"]) == pytest.approx(17000.0)
    assert float(data["available_value"]) == pytest.approx(13600.0)
    assert out_file.is_file()
