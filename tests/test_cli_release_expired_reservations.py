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


def test_cli_release_expired_reservations_dry_run_and_apply(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_release_expired_res.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh1 = wh_repo.save(Warehouse(id=None, name="D?p?t Exp Res 1", location="M?d?a"))
    wh2 = wh_repo.save(Warehouse(id=None, name="D?p?t Exp Res 2", location="Blida"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh1.id,
            code="Z-EXP-R1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh2.id,
            code="Z-EXP-R2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-EXPR", name="NPK Exp Res", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)

    b_exp_wh1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-EXP-R1",
            quantity=120.0,
            reserved_quantity=45.0,
            expires_at=now_utc - timedelta(days=5),
        )
    )
    b_valid_wh1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-VALID-R1",
            quantity=200.0,
            reserved_quantity=30.0,
            expires_at=now_utc + timedelta(days=20),
        )
    )
    b_exp_wh2 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-EXP-R2",
            quantity=90.0,
            reserved_quantity=25.0,
            expires_at=now_utc - timedelta(days=2),
        )
    )

    assert (
        wh1.id is not None
        and b_exp_wh1.id is not None
        and b_valid_wh1.id is not None
        and b_exp_wh2.id is not None
    )
    engine.dispose()

    res_dry = runner.invoke(
        app,
        [
            "release-expired-reservations",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh1.id),
            "--dry-run",
            "--json",
        ],
    )
    assert res_dry.exit_code == 0, res_dry.output
    data_dry = json.loads(res_dry.output)
    assert data_dry["dry_run"] is True
    assert int(data_dry["released_batches_count"]) == 1
    assert float(data_dry["released_quantity"]) == pytest.approx(45.0)
    assert float(batch_repo.get_by_id(int(b_exp_wh1.id)).reserved_quantity) == pytest.approx(45.0)

    res_apply = runner.invoke(
        app,
        [
            "release-expired-reservations",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh1.id),
            "--json",
        ],
    )
    assert res_apply.exit_code == 0, res_apply.output
    data_apply = json.loads(res_apply.output)
    assert data_apply["dry_run"] is False
    assert int(data_apply["released_batches_count"]) == 1
    assert float(data_apply["released_quantity"]) == pytest.approx(45.0)
    assert float(batch_repo.get_by_id(int(b_exp_wh1.id)).reserved_quantity) == pytest.approx(0.0)
    assert float(batch_repo.get_by_id(int(b_valid_wh1.id)).reserved_quantity) == pytest.approx(30.0)
    assert float(batch_repo.get_by_id(int(b_exp_wh2.id)).reserved_quantity) == pytest.approx(25.0)

    res_txt = runner.invoke(app, ["release-expired-reservations", "--db", db_str])
    assert res_txt.exit_code == 0, res_txt.output
    assert "R?servations expir?es lib?r?es" in res_txt.output

    missing_res = runner.invoke(
        app, ["release-expired-reservations", "--db", db_str, "--warehouse-id", "999999"]
    )
    assert missing_res.exit_code != 0
