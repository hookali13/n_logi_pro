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


def test_cli_release_all_reservations_clears_batch_reservations_and_handles_missing(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_release_all.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t CLI R?s", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-CLI-RES",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="MAP-12", name="Engrais MAP", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-CLI-RES-1",
            quantity=35.0,
            reserved_quantity=15.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=25),
        )
    )

    res_ok = runner.invoke(app, ["release-all-reservations", str(batch.id), "--db", db_str])
    assert res_ok.exit_code == 0, res_ok.output

    reloaded = batch_repo.get_by_id(int(batch.id))
    assert reloaded is not None
    assert float(reloaded.reserved_quantity or 0.0) == pytest.approx(0.0)

    res_again = runner.invoke(app, ["release-all-reservations", str(batch.id), "--db", db_str])
    assert res_again.exit_code == 0, res_again.output

    res_missing = runner.invoke(app, ["release-all-reservations", "999999", "--db", db_str])
    assert res_missing.exit_code == 1
