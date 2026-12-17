from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def test_cli_expiring_batches_window_and_filters(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_expiring_batches.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh1 = wh_repo.save(Warehouse(id=None, name="D?p?t P?remption 1", location="M?d?a"))
    wh2 = wh_repo.save(Warehouse(id=None, name="D?p?t P?remption 2", location="Blida"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh1.id,
            code="Z-EXP-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=4000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh2.id,
            code="Z-EXP-2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=4000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-EXP-W", name="NPK P?remption", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)

    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-ALREADY-EXP",
            quantity=100.0,
            reserved_quantity=0.0,
            expires_at=now_utc - timedelta(days=4),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-SOON-5D",
            quantity=150.0,
            reserved_quantity=20.0,
            expires_at=now_utc + timedelta(days=5),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-FAR-30D",
            quantity=500.0,
            reserved_quantity=0.0,
            expires_at=now_utc + timedelta(days=30),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-WH2-EXP",
            quantity=250.0,
            reserved_quantity=0.0,
            expires_at=now_utc - timedelta(days=2),
        )
    )

    assert wh1.id is not None and wh2.id is not None
    engine.dispose()

    res_win = runner.invoke(
        app,
        [
            "expiring-batches",
            "--db",
            db_str,
            "--within-days",
            "7",
            "--warehouse-id",
            str(wh1.id),
            "--json",
        ],
    )
    assert res_win.exit_code == 0, res_win.output
    data_win = json.loads(res_win.output)
    assert isinstance(data_win, dict)
    assert "batches" in data_win

    res_txt = runner.invoke(app, ["expiring-batches", "--db", db_str, "--within-days", "7"])
    assert res_txt.exit_code == 0, res_txt.output
    assert len(res_txt.output.strip()) > 0

    bad_days = runner.invoke(app, ["expiring-batches", "--db", db_str, "--within-days", "-1"])
    assert bad_days.exit_code != 0
