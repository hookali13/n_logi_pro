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


def test_cli_zone_stock_aggregates_zone_batches_only(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_zone_stock.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Zone Stock", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-A",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-B",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="SOP-ZONE", name="Sulfate Potasse", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=50)

    batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z1.id, batch_code="ZA-1", quantity=150.0, reserved_quantity=30.0, expires_at=exp)
    )
    batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z1.id, batch_code="ZA-2", quantity=100.0, reserved_quantity=20.0, expires_at=exp)
    )
    batch_repo.save(
        StockBatch(id=None, product_id=prod.id, zone_id=z2.id, batch_code="ZB-1", quantity=500.0, reserved_quantity=100.0, expires_at=exp)
    )

    assert z1.id is not None
    engine.dispose()

    res_json = runner.invoke(app, ["zone-stock", "--db", db_str, "--zone-id", str(z1.id), "--json"])
    assert res_json.exit_code == 0, res_json.output
    payload = json.loads(res_json.output)
    assert int(payload["zone_id"]) == int(z1.id)
    assert int(payload["batch_count"]) == 2
    assert float(payload["total_quantity"]) == pytest.approx(250.0)
    assert float(payload["reserved_quantity"]) == pytest.approx(50.0)
    assert float(payload["available_quantity"]) == pytest.approx(200.0)
    assert float(payload["remaining_capacity_kg"]) == pytest.approx(2250.0)

    res_txt = runner.invoke(app, ["zone-stock", "--db", db_str, "--zone-id", str(z1.id)])
    assert res_txt.exit_code == 0, res_txt.output
    assert "Z-A" in res_txt.output

    missing_res = runner.invoke(app, ["zone-stock", "--db", db_str, "--zone-id", "999999"])
    assert missing_res.exit_code != 0
