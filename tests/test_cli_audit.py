from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from typer.testing import CliRunner

from n_logi_pro.cli import app
from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)

runner = CliRunner()


def _seed_audit_db(db_file: Path) -> tuple[str, int, int]:
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Audit", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-AUD-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=100.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-20", name="Engrais NPK 20-20-20", product_type="fertilizer", unit="kg")
    )

    now = datetime.now(timezone.utc)
    # 60 kg dans une zone de 100 kg -> 60% d'utilisation (satur?e si threshold <= 0.6, ok si threshold > 0.6)
    batch_active = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-AUD-ACTIVE",
            quantity=60.0,
            reserved_quantity=0.0,
            expires_at=now + timedelta(days=5),
        )
    )
    batch_expired = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-AUD-EXP",
            quantity=10.0,
            reserved_quantity=0.0,
            expires_at=now - timedelta(days=2),
        )
    )
    assert batch_active.id is not None and batch_expired.id is not None
    assert wh.id is not None and zone.id is not None
    return db_str, int(wh.id), int(zone.id)


def test_cli_audit_threshold_and_expiration_window(tmp_path: Path) -> None:
    db_str, wh_id, _ = _seed_audit_db(tmp_path / "cli_audit.db")

    # Seuil ?lev? (0.95) -> zone ? 60% non satur?e, mais lot expir? d?tect?
    res_high_thresh = runner.invoke(
        app,
        ["audit", "--db", db_str, "--warehouse-id", str(wh_id), "--threshold", "0.95"],
    )
    assert res_high_thresh.exit_code == 0, res_high_thresh.output
    assert "Zones satur?es : 0" in res_high_thresh.output
    assert "Expir?s : 1" in res_high_thresh.output

    # Seuil bas (0.50) -> zone ? 60% d?tect?e comme satur?e
    res_low_thresh = runner.invoke(
        app,
        ["audit", "--db", db_str, "--warehouse-id", str(wh_id), "--threshold", "0.50"],
    )
    assert res_low_thresh.exit_code == 0, res_low_thresh.output
    assert "Zones satur?es : 1" in res_low_thresh.output

    # V?rification de la prise en compte ?ventuelle de within_days sur le service et la CLI
    sig = inspect.signature(StockService.audit_warehouse_compliance)
    if "within_days" in sig.parameters:
        res_window = runner.invoke(
            app,
            [
                "audit",
                "--db",
                db_str,
                "--warehouse-id",
                str(wh_id),
                "--threshold",
                "0.95",
                "--within-days",
                "10",
            ],
        )
        assert res_window.exit_code == 0, res_window.output


def test_cli_audit_unknown_warehouse_exits_nonzero(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_audit_missing.db"
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    res = runner.invoke(app, ["audit", "--db", db_str, "--warehouse-id", "999999"])
    assert res.exit_code != 0
