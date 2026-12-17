from __future__ import annotations

import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from typer.testing import CliRunner

from n_logi_pro.cli import app
from n_logi_pro.domain.models import Product, StockBatch, StockMovement, StorageZone, Warehouse
from n_logi_pro.infrastructure import repositories_sqlite as repo_mod
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)

runner = CliRunner()


def _make_movement(*, batch_id: int, movement_type: str, quantity: float, reason: str) -> StockMovement:
    params = inspect.signature(StockMovement).parameters
    kwargs: dict[str, object] = {}
    if "id" in params:
        kwargs["id"] = None
    if "batch_id" in params:
        kwargs["batch_id"] = batch_id
    if "movement_type" in params:
        kwargs["movement_type"] = movement_type
    elif "type" in params:
        kwargs["type"] = movement_type
    if "quantity" in params:
        kwargs["quantity"] = quantity
    elif "delta" in params:
        kwargs["delta"] = quantity
    if "reason" in params:
        kwargs["reason"] = reason
    elif "note" in params:
        kwargs["note"] = reason
    return StockMovement(**kwargs)


def test_cli_reconcile_batches_from_movements_dry_run_and_apply(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_reconcile_batches.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t R?conciliation", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-REC-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-REC", name="NPK R?conciliation", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)

    # Quantit? initiale erron?e ? 999.0 alors que les mouvements totalisent 200.0 - 40.0 = 160.0
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-REC-1",
            quantity=999.0,
            reserved_quantity=0.0,
            expires_at=exp,
        )
    )
    assert batch.id is not None and wh.id is not None

    mv_repo_cls = getattr(repo_mod, "StockMovementRepositoryImpl", None)
    assert mv_repo_cls is not None
    mv_repo = mv_repo_cls(db_str)
    mv_repo.save(_make_movement(batch_id=int(batch.id), movement_type="in", quantity=200.0, reason="Entr?e"))
    mv_repo.save(_make_movement(batch_id=int(batch.id), movement_type="out", quantity=40.0, reason="Sortie"))
    mv_repo.db_manager.get_engine().dispose()
    engine.dispose()

    res_dry = runner.invoke(
        app,
        [
            "reconcile-batches-from-movements",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--dry-run",
            "--json",
        ],
    )
    assert res_dry.exit_code == 0, res_dry.output
    data_dry = json.loads(res_dry.output)
    assert data_dry["dry_run"] is True
    assert int(data_dry["reconciled_batches_count"]) == 1
    assert float(data_dry["batches"][0]["expected_quantity"]) == pytest.approx(160.0)
    assert float(batch_repo.get_by_id(int(batch.id)).quantity) == pytest.approx(999.0)

    res_apply = runner.invoke(
        app,
        [
            "reconcile-batches-from-movements",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--json",
        ],
    )
    assert res_apply.exit_code == 0, res_apply.output
    data_apply = json.loads(res_apply.output)
    assert data_apply["dry_run"] is False
    assert int(data_apply["reconciled_batches_count"]) == 1
    assert float(batch_repo.get_by_id(int(batch.id)).quantity) == pytest.approx(160.0)

    res_txt = runner.invoke(app, ["reconcile-batches-from-movements", "--db", db_str])
    assert res_txt.exit_code == 0, res_txt.output
    assert "R?conciliation des lots par mouvements" in res_txt.output
