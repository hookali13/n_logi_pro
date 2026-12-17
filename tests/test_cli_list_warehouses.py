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


def test_cli_list_warehouses_and_zones_text_and_json(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_list_warehouses.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh1 = wh_repo.save(Warehouse(id=None, name="D?p?t Nord", location="M?d?a"))
    wh2 = wh_repo.save(Warehouse(id=None, name="D?p?t Sud", location="Blida"))

    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh1.id,
            code="Z-N1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1500.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh2.id,
            code="Z-S1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-LST", name="NPK Liste", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)

    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-N1",
            quantity=350.0,
            reserved_quantity=50.0,
            expires_at=exp,
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-S1",
            quantity=600.0,
            reserved_quantity=100.0,
            expires_at=exp,
        )
    )

    assert wh1.id is not None and wh2.id is not None
    engine.dispose()

    res_all_json = runner.invoke(app, ["list-warehouses", "--db", db_str, "--json"])
    assert res_all_json.exit_code == 0, res_all_json.output
    data_all = json.loads(res_all_json.output)
    assert int(data_all["warehouse_count"]) == 2

    res_wh1_json = runner.invoke(
        app,
        ["list-warehouses", "--db", db_str, "--warehouse-id", str(wh1.id), "--json"],
    )
    assert res_wh1_json.exit_code == 0, res_wh1_json.output
    data_wh1 = json.loads(res_wh1_json.output)
    assert int(data_wh1["warehouse_count"]) == 1
    wh1_entry = data_wh1["warehouses"][0]
    assert int(wh1_entry["zone_count"]) == 1
    assert float(wh1_entry["total_load_kg"]) == pytest.approx(350.0)
    assert float(wh1_entry["remaining_capacity_kg"]) == pytest.approx(1150.0)

    res_txt = runner.invoke(app, ["list-warehouses", "--db", db_str])
    assert res_txt.exit_code == 0, res_txt.output
    assert "D?p?t Nord" in res_txt.output
    assert "Z-N1" in res_txt.output

    missing_res = runner.invoke(app, ["list-warehouses", "--db", db_str, "--warehouse-id", "999999"])
    assert missing_res.exit_code != 0
