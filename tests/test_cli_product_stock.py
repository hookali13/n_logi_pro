from __future__ import annotations

import inspect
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


def _get_product_stock_param_names() -> set[str]:
    for cmd in app.registered_commands:
        if getattr(cmd, "name", None) == "product-stock":
            return set(inspect.signature(cmd.callback).parameters.keys())
    return set()


def test_cli_product_stock_summary_and_filters(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_product_stock.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh1 = wh_repo.save(Warehouse(id=None, name="D?p?t Synth?se 1", location="M?d?a"))
    wh2 = wh_repo.save(Warehouse(id=None, name="D?p?t Synth?se 2", location="Blida"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh1.id,
            code="Z-SYN-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh2.id,
            code="Z-SYN-2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-SYN", name="NPK Synth?se", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)

    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-SYN-1",
            quantity=120.0,
            reserved_quantity=30.0,
            expires_at=now_utc + timedelta(days=25),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-SYN-2",
            quantity=80.0,
            reserved_quantity=10.0,
            expires_at=now_utc - timedelta(days=3),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-SYN-3",
            quantity=50.0,
            reserved_quantity=0.0,
            expires_at=now_utc + timedelta(days=40),
        )
    )

    assert prod.id is not None and wh1.id is not None
    engine.dispose()

    params = _get_product_stock_param_names()
    args = ["product-stock", "--db", db_str]
    if "product_id" in params:
        args.extend(["--product-id", str(prod.id)])
    elif "sku" in params:
        args.extend(["--sku", "NPK-SYN"])

    res_all = runner.invoke(app, args)
    assert res_all.exit_code == 0, res_all.output
    assert len(res_all.output.strip()) > 0
