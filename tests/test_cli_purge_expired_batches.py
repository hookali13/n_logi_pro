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


def test_cli_purge_expired_batches_respects_reservations_and_warehouse(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_purge_expired_batches.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh1 = wh_repo.save(Warehouse(id=None, name="D?p?t Purge 1", location="M?d?a"))
    wh2 = wh_repo.save(Warehouse(id=None, name="D?p?t Purge 2", location="Blida"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh1.id,
            code="Z-PRG-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh2.id,
            code="Z-PRG-2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-PRG", name="NPK Purge", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)

    b_exp_free_wh1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-EXP-FREE-1",
            quantity=140.0,
            reserved_quantity=0.0,
            expires_at=now_utc - timedelta(days=7),
        )
    )
    b_exp_res_wh1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-EXP-RES-1",
            quantity=95.0,
            reserved_quantity=25.0,
            expires_at=now_utc - timedelta(days=3),
        )
    )
    b_valid_free_wh1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-VALID-FREE-1",
            quantity=180.0,
            reserved_quantity=0.0,
            expires_at=now_utc + timedelta(days=30),
        )
    )
    b_exp_free_wh2 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-EXP-FREE-2",
            quantity=110.0,
            reserved_quantity=0.0,
            expires_at=now_utc - timedelta(days=4),
        )
    )

    assert (
        wh1.id is not None
        and b_exp_free_wh1.id is not None
        and b_exp_res_wh1.id is not None
        and b_valid_free_wh1.id is not None
        and b_exp_free_wh2.id is not None
    )
    engine.dispose()

    res_dry = runner.invoke(
        app,
        [
            "purge-expired-batches",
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
    assert int(data_dry["purged_batches_count"]) == 1
    assert float(data_dry["purged_quantity"]) == pytest.approx(140.0)
    assert batch_repo.get_by_id(int(b_exp_free_wh1.id)) is not None

    res_apply = runner.invoke(
        app,
        [
            "purge-expired-batches",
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
    assert int(data_apply["purged_batches_count"]) == 1
    assert int(data_apply["skipped_reserved_expired_batches_count"]) == 1
    assert float(data_apply["purged_quantity"]) == pytest.approx(140.0)

    assert batch_repo.get_by_id(int(b_exp_free_wh1.id)) is None
    assert batch_repo.get_by_id(int(b_exp_res_wh1.id)) is not None
    assert batch_repo.get_by_id(int(b_valid_free_wh1.id)) is not None
    assert batch_repo.get_by_id(int(b_exp_free_wh2.id)) is not None

    res_txt = runner.invoke(app, ["purge-expired-batches", "--db", db_str])
    assert res_txt.exit_code == 0, res_txt.output
    assert "Lots expir?s sans r?servation" in res_txt.output

    missing_res = runner.invoke(
        app, ["purge-expired-batches", "--db", db_str, "--warehouse-id", "999999"]
    )
    assert missing_res.exit_code != 0
