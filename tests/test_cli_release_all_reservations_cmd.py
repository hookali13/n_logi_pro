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


def test_cli_release_all_reservations_updates_batch_and_rejects_missing(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_release_res.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t R?servations CLI", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-RES-CLI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="MAP-CLI", name="Engrais MAP CLI", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-RES-CLI-1",
            quantity=200.0,
            reserved_quantity=75.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=45),
        )
    )

    assert batch.id is not None
    res = runner.invoke(
        app,
        ["release-all-reservations", str(batch.id), "--db", db_str],
    )
    assert res.exit_code == 0, res.output

    reloaded = batch_repo.get_by_id(int(batch.id))
    assert reloaded is not None
    assert float(reloaded.reserved_quantity) == pytest.approx(0.0)
    assert float(reloaded.quantity) == pytest.approx(200.0)

    missing_res = runner.invoke(
        app,
        ["release-all-reservations", "999999", "--db", db_str],
    )
    assert missing_res.exit_code != 0
