from __future__ import annotations

import json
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


def test_cli_search_batches_by_code_product_zone_and_availability(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_search_batches.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Recherche", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SRCH-A",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SRCH-B",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    p1 = prod_repo.save(
        Product(id=None, sku="NPK-SRCH-1", name="NPK Recherche 1", product_type="fertilizer", unit="kg")
    )
    p2 = prod_repo.save(
        Product(id=None, sku="NPK-SRCH-2", name="NPK Recherche 2", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)

    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p1.id,
            zone_id=z1.id,
            batch_code="LOT-ALPHA-101",
            quantity=300.0,
            reserved_quantity=50.0,
            expires_at=now_utc + timedelta(days=30),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p1.id,
            zone_id=z2.id,
            batch_code="LOT-ALPHA-102",
            quantity=100.0,
            reserved_quantity=100.0,
            expires_at=now_utc + timedelta(days=20),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=p2.id,
            zone_id=z1.id,
            batch_code="LOT-BETA-EXP",
            quantity=200.0,
            reserved_quantity=0.0,
            expires_at=now_utc - timedelta(days=3),
        )
    )

    engine.dispose()

    # Recherche par code partiel + disponibilit? minimale >= 200
    res_code_avail = runner.invoke(
        app,
        [
            "search-batches",
            "--db",
            db_str,
            "--batch-code",
            "ALPHA",
            "--min-available",
            "200",
            "--json",
        ],
    )
    assert res_code_avail.exit_code == 0, res_code_avail.output
    data_ca = json.loads(res_code_avail.output)
    assert int(data_ca["batch_count"]) == 1
    assert data_ca["batches"][0]["batch_code"] == "LOT-ALPHA-101"
    assert float(data_ca["batches"][0]["available_quantity"]) == pytest.approx(250.0)

    # Recherche par zone + exclusion des lots expir?s
    res_zone = runner.invoke(
        app,
        [
            "search-batches",
            "--db",
            db_str,
            "--zone-code",
            "Z-SRCH-A",
            "--exclude-expired",
            "--json",
        ],
    )
    assert res_zone.exit_code == 0, res_zone.output
    data_z = json.loads(res_zone.output)
    assert int(data_z["batch_count"]) == 1
    assert data_z["batches"][0]["batch_code"] == "LOT-ALPHA-101"

    # Recherche par SKU
    res_sku = runner.invoke(
        app,
        ["search-batches", "--db", db_str, "--sku", "NPK-SRCH-2"],
    )
    assert res_sku.exit_code == 0, res_sku.output
    assert "LOT-BETA-EXP" in res_sku.output

    bad_min = runner.invoke(
        app,
        ["search-batches", "--db", db_str, "--min-available", "-5"],
    )
    assert bad_min.exit_code != 0
