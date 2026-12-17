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


def _make_movement(
    *,
    batch_id: int,
    product_id: int,
    movement_type: str,
    quantity: float,
    reason: str,
) -> StockMovement:
    params = inspect.signature(StockMovement).parameters
    kwargs: dict[str, object] = {}
    if "id" in params:
        kwargs["id"] = None
    if "batch_id" in params:
        kwargs["batch_id"] = batch_id
    if "product_id" in params:
        kwargs["product_id"] = product_id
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


def test_cli_list_movements_filters_and_formats(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_list_movements.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Mouvements", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-MV-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod1 = prod_repo.save(
        Product(id=None, sku="NPK-MV1", name="NPK Mvt 1", product_type="fertilizer", unit="kg")
    )
    prod2 = prod_repo.save(
        Product(id=None, sku="NPK-MV2", name="NPK Mvt 2", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)
    b1 = batch_repo.save(
        StockBatch(id=None, product_id=prod1.id, zone_id=zone.id, batch_code="LOT-MV1", quantity=200.0, reserved_quantity=0.0, expires_at=exp)
    )
    b2 = batch_repo.save(
        StockBatch(id=None, product_id=prod2.id, zone_id=zone.id, batch_code="LOT-MV2", quantity=150.0, reserved_quantity=0.0, expires_at=exp)
    )

    assert b1.id is not None and b2.id is not None and prod1.id is not None and prod2.id is not None

    mv_repo_cls = getattr(repo_mod, "StockMovementRepositoryImpl", None)
    if mv_repo_cls is not None:
        mv_repo = mv_repo_cls(db_str)
        mv_repo.save(_make_movement(batch_id=int(b1.id), product_id=int(prod1.id), movement_type="in", quantity=200.0, reason="R?ception"))
        mv_repo.save(_make_movement(batch_id=int(b1.id), product_id=int(prod1.id), movement_type="adjustment", quantity=15.0, reason="Ajustement"))
        mv_repo.save(_make_movement(batch_id=int(b2.id), product_id=int(prod2.id), movement_type="in", quantity=150.0, reason="R?ception 2"))
        mv_repo.db_manager.get_engine().dispose()

    engine.dispose()

    res_all = runner.invoke(app, ["list-movements", "--db", db_str, "--json"])
    assert res_all.exit_code == 0, res_all.output
    data_all = json.loads(res_all.output)
    assert isinstance(data_all, dict)
    assert "movement_count" in data_all

    if mv_repo_cls is not None:
        assert int(data_all["movement_count"]) == 3

        res_filtered = runner.invoke(
            app,
            [
                "list-movements",
                "--db",
                db_str,
                "--batch-id",
                str(b1.id),
                "--movement-type",
                "adjustment",
                "--json",
            ],
        )
        assert res_filtered.exit_code == 0, res_filtered.output
        data_filtered = json.loads(res_filtered.output)
        assert int(data_filtered["movement_count"]) == 1
        assert float(data_filtered["movements"][0]["quantity"]) == pytest.approx(15.0)

        res_limited = runner.invoke(
            app,
            ["list-movements", "--db", db_str, "--limit", "2", "--json"],
        )
        assert res_limited.exit_code == 0, res_limited.output
        assert int(json.loads(res_limited.output)["movement_count"]) == 2

    res_txt = runner.invoke(app, ["list-movements", "--db", db_str])
    assert res_txt.exit_code == 0, res_txt.output
    assert "Mouvements de stock" in res_txt.output
