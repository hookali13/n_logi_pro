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


def test_cli_reconcile_warehouse_dry_run_and_apply(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_reconcile_warehouse.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t R?conciliation", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-REC-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-REC", name="NPK R?conciliation", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=45)
    b1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-REC-1",
            quantity=120.0,
            reserved_quantity=180.0,
            expires_at=exp,
        )
    )
    b2 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-REC-2",
            quantity=90.0,
            reserved_quantity=20.0,
            expires_at=exp,
        )
    )

    assert wh.id is not None and b1.id is not None and b2.id is not None
    engine.dispose()

    res_dry = runner.invoke(
        app,
        [
            "reconcile-warehouse",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--dry-run",
            "--json",
        ],
    )
    assert res_dry.exit_code == 0, res_dry.output
    data_dry = json.loads(res_dry.output)
    assert data_dry["dry_run"] is True
    assert int(data_dry["reconciled_batches_count"]) == 1
    assert float(batch_repo.get_by_id(int(b1.id)).reserved_quantity) == pytest.approx(180.0)

    res_apply = runner.invoke(
        app,
        [
            "reconcile-warehouse",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--json",
        ],
    )
    assert res_apply.exit_code == 0, res_apply.output
    data_apply = json.loads(res_apply.output)
    assert data_apply["dry_run"] is False
    assert int(data_apply["reconciled_batches_count"]) == 1
    assert float(batch_repo.get_by_id(int(b1.id)).reserved_quantity) == pytest.approx(120.0)
    assert float(batch_repo.get_by_id(int(b2.id)).reserved_quantity) == pytest.approx(20.0)

    missing_res = runner.invoke(app, ["reconcile-warehouse", "--db", db_str, "--warehouse-id", "999999"])
    assert missing_res.exit_code != 0
