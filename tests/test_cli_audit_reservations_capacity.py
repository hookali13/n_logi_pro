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


def test_cli_audit_reservations_and_zone_capacity(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_audit_res_cap.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh1 = wh_repo.save(Warehouse(id=None, name="D?p?t Audit 1", location="M?d?a"))
    wh2 = wh_repo.save(Warehouse(id=None, name="D?p?t Audit 2", location="Blida"))

    # Zone 1 : capacit? max 500 kg, mais 2 lots totalisant 650 kg -> d?passement capacit?
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh1.id,
            code="Z-AUD-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=500.0,
        )
    )
    # Zone 2 dans wh2 : lot expir? avec r?servation active
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh2.id,
            code="Z-AUD-2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-AUD", name="NPK Audit", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)

    # Lot 1 : reserved_quantity (300) > quantity (250)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-AUD-OVER-RES",
            quantity=250.0,
            reserved_quantity=300.0,
            expires_at=now_utc + timedelta(days=20),
        )
    )
    # Lot 2 : porte la charge de z1 ? 650 kg (> 500 kg)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-AUD-CAP",
            quantity=400.0,
            reserved_quantity=50.0,
            expires_at=now_utc + timedelta(days=25),
        )
    )
    # Lot 3 dans wh2 : expir? (-5j) mais avec r?servation active (15 kg)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z2.id,
            batch_code="LOT-AUD-EXP-RES",
            quantity=120.0,
            reserved_quantity=15.0,
            expires_at=now_utc - timedelta(days=5),
        )
    )

    assert wh1.id is not None and wh2.id is not None
    engine.dispose()

    res_wh1 = runner.invoke(
        app,
        [
            "audit-reservations-capacity",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh1.id),
            "--json",
        ],
    )
    assert res_wh1.exit_code == 0, res_wh1.output
    data_wh1 = json.loads(res_wh1.output)
    assert data_wh1["ok"] is False
    assert int(data_wh1["reservation_issue_count"]) == 1
    assert int(data_wh1["capacity_issue_count"]) == 1

    res_strict = runner.invoke(
        app,
        [
            "audit-reservations-capacity",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh1.id),
            "--strict",
        ],
    )
    assert res_strict.exit_code == 1

    res_txt = runner.invoke(app, ["audit-reservations-capacity", "--db", db_str])
    assert res_txt.exit_code == 0, res_txt.output
    assert "Audit r?servations & capacit?s" in res_txt.output
