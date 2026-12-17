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


def _sum_product_stock(batch_repo: StockBatchRepositoryImpl, product_id: int, batch_ids: list[int]) -> float:
    if hasattr(batch_repo, "list_by_product"):
        return sum(float(b.quantity) for b in batch_repo.list_by_product(product_id))
    total = 0.0
    for bid in batch_ids:
        loaded = batch_repo.get_by_id(bid)
        if loaded is not None:
            total += float(loaded.quantity)
    return total


def test_cli_fefo_fifo_plan_and_consume_and_errors(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_fefo_fifo.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t FEFO/FIFO CLI", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-FEFO-CLI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="UREE-CLI", name="Ur?e CLI", product_type="fertilizer", unit="kg")
    )

    now = datetime.now(timezone.utc)
    b1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-CLI-1",
            quantity=70.0,
            reserved_quantity=0.0,
            expires_at=now + timedelta(days=12),
        )
    )
    b2 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-CLI-2",
            quantity=90.0,
            reserved_quantity=0.0,
            expires_at=now + timedelta(days=80),
        )
    )

    assert prod.id is not None and b1.id is not None and b2.id is not None

    plan_res = runner.invoke(
        app,
        [
            "fefo-fifo",
            "--db",
            db_str,
            "--product-id",
            str(prod.id),
            "--quantity",
            "30.0",
            "--strategy",
            "FEFO",
            "--plan-only",
            "--json",
        ],
    )
    assert plan_res.exit_code == 0, plan_res.output
    assert _sum_product_stock(batch_repo, int(prod.id), [int(b1.id), int(b2.id)]) == pytest.approx(160.0)

    consume_res = runner.invoke(
        app,
        [
            "fefo-fifo",
            "--db",
            db_str,
            "--product-id",
            str(prod.id),
            "--quantity",
            "30.0",
            "--strategy",
            "FEFO",
            "--consume",
            "--reason",
            "Sortie CLI FEFO",
        ],
    )
    assert consume_res.exit_code == 0, consume_res.output
    assert _sum_product_stock(batch_repo, int(prod.id), [int(b1.id), int(b2.id)]) == pytest.approx(130.0)

    bad_prod = runner.invoke(
        app,
        ["fefo-fifo", "--db", db_str, "--product-id", "999999", "--quantity", "10.0"],
    )
    assert bad_prod.exit_code != 0

    bad_strat = runner.invoke(
        app,
        [
            "fefo-fifo",
            "--db",
            db_str,
            "--product-id",
            str(prod.id),
            "--quantity",
            "10.0",
            "--strategy",
            "LIFO",
        ],
    )
    assert bad_strat.exit_code != 0
