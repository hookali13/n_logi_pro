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


def test_cli_transfer_batch_partial_full_and_validation(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_transfer_batch.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Transfert", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SRC",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=4000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-DST",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=4000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-XFER", name="NPK Transfert", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=40)
    b1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-XFER-1",
            quantity=200.0,
            reserved_quantity=20.0,
            expires_at=exp,
        )
    )
    b2 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-XFER-2",
            quantity=75.0,
            reserved_quantity=0.0,
            expires_at=exp,
        )
    )

    assert b1.id is not None and b2.id is not None and z1.id is not None and z2.id is not None
    engine.dispose()

    res_partial = runner.invoke(
        app,
        [
            "transfer-batch",
            "--db",
            db_str,
            "--batch-id",
            str(b1.id),
            "--target-zone-id",
            str(z2.id),
            "--quantity",
            "80.0",
            "--json",
        ],
    )
    assert res_partial.exit_code == 0, res_partial.output
    data_partial = json.loads(res_partial.output)
    assert float(data_partial["transferred_quantity"]) == pytest.approx(80.0)
    assert float(batch_repo.get_by_id(int(b1.id)).quantity) == pytest.approx(120.0)

    z2_batches_after_partial = batch_repo.list_by_zone(int(z2.id))
    assert pytest.approx(sum(float(b.quantity) for b in z2_batches_after_partial)) == 80.0

    res_full = runner.invoke(
        app,
        [
            "transfer-batch",
            "--db",
            db_str,
            "--batch-id",
            str(b2.id),
            "--target-zone-id",
            str(z2.id),
            "--json",
        ],
    )
    assert res_full.exit_code == 0, res_full.output
    z2_batches_after_full = batch_repo.list_by_zone(int(z2.id))
    assert pytest.approx(sum(float(b.quantity) for b in z2_batches_after_full)) == 155.0

    same_zone_res = runner.invoke(
        app,
        [
            "transfer-batch",
            "--db",
            db_str,
            "--batch-id",
            str(b1.id),
            "--target-zone-id",
            str(z1.id),
        ],
    )
    assert same_zone_res.exit_code != 0

    over_avail_res = runner.invoke(
        app,
        [
            "transfer-batch",
            "--db",
            db_str,
            "--batch-id",
            str(b1.id),
            "--target-zone-id",
            str(z2.id),
            "--quantity",
            "9999.0",
        ],
    )
    assert over_avail_res.exit_code != 0
