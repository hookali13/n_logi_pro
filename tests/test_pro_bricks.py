from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from n_logi_pro.domain.exceptions import InsufficientStockError
from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def _setup_pro_env(tmp_path: Path):
    db_file = str(tmp_path / "pro_bricks.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Pro Mitidja", location="Blida"))
    z_full = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SAT",
            compatible_product_types=["fertilizer", "agro"],
            max_capacity_kg=100.0,
        )
    )
    z_ok = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-OK",
            compatible_product_types=["fertilizer", "agro"],
            max_capacity_kg=1000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="SEM-01", name="Semences Certifi?es", product_type="agro", unit="kg")
    )

    now = datetime.now(timezone.utc)
    b_soon = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_full.id,
            batch_code="LOT-SOON",
            quantity=60.0,
            expires_at=now + timedelta(days=5),
        )
    )
    b_later = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_ok.id,
            batch_code="LOT-LATER",
            quantity=80.0,
            expires_at=now + timedelta(days=40),
        )
    )
    b_exp = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_full.id,
            batch_code="LOT-EXP",
            quantity=35.0,
            expires_at=now - timedelta(days=2),
        )
    )

    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, db_file, wh.id, prod.id, b_soon, b_later, b_exp


class TestProBricks:
    def test_fefo_and_fifo_allocation_and_consumption(self, tmp_path: Path) -> None:
        service, _, _, prod_id, b_soon, b_later, _ = _setup_pro_env(tmp_path)

        # FEFO priorise LOT-SOON (60.0) puis LOT-LATER (30.0) en ignorant LOT-EXP
        fefo_plan = service.plan_outbound_allocation(prod_id, quantity=90.0, strategy="fefo")
        assert [(step["batch_code"], step["allocated_quantity"]) for step in fefo_plan] == [
            ("LOT-SOON", 60.0),
            ("LOT-LATER", 30.0),
        ]

        # FIFO suit l'ordre de cr?ation (b_soon puis b_later)
        fifo_plan = service.plan_outbound_allocation(prod_id, quantity=70.0, strategy="fifo")
        assert [(step["batch_code"], step["allocated_quantity"]) for step in fifo_plan] == [
            ("LOT-SOON", 60.0),
            ("LOT-LATER", 10.0),
        ]

        consumed = service.consume_outbound_allocation(
            prod_id, quantity=75.0, strategy="fefo", reason="Commande coop?rative"
        )
        assert len(consumed) == 2
        assert consumed[0][0].quantity == pytest.approx(0.0)
        assert consumed[1][0].quantity == pytest.approx(65.0)

        with pytest.raises(InsufficientStockError):
            service.plan_outbound_allocation(prod_id, quantity=9999.0, strategy="fefo")

    def test_compliance_audit_detects_expired_and_saturated_zones(self, tmp_path: Path) -> None:
        service, _, wh_id, _, _, _, _ = _setup_pro_env(tmp_path)
        audit = service.audit_warehouse_compliance(wh_id, high_utilization_threshold=0.9)

        assert audit["is_compliant"] is False
        assert audit["expired_batch_count"] == 1
        assert [z["code"] for z in audit["saturated_zones"]] == ["Z-SAT"]

    def test_json_and_csv_exports(self, tmp_path: Path) -> None:
        service, _, wh_id, _, b_soon, _, _ = _setup_pro_env(tmp_path)
        service.record_outbound(b_soon.id, 10.0, reason="Pr?l?vement contr?le")

        raw_json = service.export_warehouse_summary_json(wh_id, within_days=10)
        parsed = json.loads(raw_json)
        assert parsed["warehouse_id"] == wh_id
        assert len(parsed["zones"]) == 2

        raw_csv = service.export_batch_movements_csv(b_soon.id)
        reader = csv.DictReader(io.StringIO(raw_csv))
        rows = list(reader)
        assert len(rows) == 1
        assert rows[0]["batch_code"] if "batch_code" in rows[0] else rows[0]["batch_id"] == str(b_soon.id)
        assert rows[0]["movement_type"] == "OUTBOUND"

    def test_cli_commands_if_typer_installed(self, tmp_path: Path) -> None:
        typer = pytest.importorskip("typer")
        from typer.testing import CliRunner
        from n_logi_pro.cli import app

        assert typer is not None
        _, db_file, wh_id, _, _, _, _ = _setup_pro_env(tmp_path)
        runner = CliRunner()
        res = runner.invoke(app, ["report", "--db", db_file, "--warehouse-id", str(wh_id)])
        assert res.exit_code == 0
        assert "D?p?t Pro Mitidja" in res.stdout
