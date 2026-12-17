from __future__ import annotations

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


def test_cli_release_batch_reservations_resets_reserved_quantity(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_release_batch_res.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Lib?ration CLI", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-REL-CLI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="MAP-REL", name="MAP Lib?ration", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-REL-CLI-1",
            quantity=200.0,
            reserved_quantity=45.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
    )

    assert batch.id is not None
    engine.dispose()

    res = runner.invoke(
        app,
        [
            "release-batch-reservations",
            "--db",
            db_str,
            "--batch-id",
            str(batch.id),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output

    reloaded = batch_repo.get_by_id(int(batch.id))
    assert reloaded is not None
    assert float(reloaded.reserved_quantity) == pytest.approx(0.0)
    assert float(reloaded.quantity) == pytest.approx(200.0)

    missing_res = runner.invoke(
        app,
        [
            "release-batch-reservations",
            "--db",
            db_str,
            "--batch-id",
            "999999",
        ],
    )
    assert missing_res.exit_code != 0
