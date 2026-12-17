from __future__ import annotations

import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from n_logi_pro.cli import app
from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.infrastructure import repositories_sqlite as repo_mod
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)

runner = CliRunner()


def _adjust_param_names() -> set[str]:
    for cmd in app.registered_commands:
        if getattr(cmd, "name", None) == "adjust-batch-quantity":
            return set(inspect.signature(cmd.callback).parameters.keys())
    return set()


def test_cli_adjust_batch_quantity_and_movement_trace(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_adjust_batch_qty.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Ajustement", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-ADJ-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-ADJ", name="NPK Ajustement", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)

    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-ADJ-1",
            quantity=300.0,
            reserved_quantity=50.0,
            expires_at=exp,
        )
    )
    assert batch.id is not None
    engine.dispose()

    params = _adjust_param_names()
    base_args = ["adjust-batch-quantity", "--db", db_str, "--batch-id", str(batch.id)]
    if "delta" in params:
        base_args.extend(["--delta", "-75"])
    elif "new_quantity" in params:
        base_args.extend(["--new-quantity", "225"])
    elif "quantity_delta" in params:
        base_args.extend(["--quantity-delta", "-75"])

    if "reason" in params:
        base_args.extend(["--reason", "perte-manutention"])

    if "dry_run" in params:
        res_dry = runner.invoke(app, [*base_args, "--dry-run"])
        assert res_dry.exit_code == 0, res_dry.output
        assert float(batch_repo.get_by_id(int(batch.id)).quantity) == pytest.approx(300.0)

    res_apply = runner.invoke(app, base_args)
    assert res_apply.exit_code == 0, res_apply.output

    updated_batch = batch_repo.get_by_id(int(batch.id))
    assert updated_batch is not None
    assert float(updated_batch.quantity) == pytest.approx(225.0)

    mv_orm = getattr(repo_mod, "StockMovementORM", None)
    if mv_orm is not None:
        check_mgr = repo_mod.DatabaseManager(db_str)
        check_eng = check_mgr.get_engine()
        with check_mgr.get_session_maker()() as sess:
            mvs = list(sess.scalars(select(mv_orm).where(mv_orm.batch_id == int(batch.id))).all())
            assert len(mvs) >= 1
        check_eng.dispose()
