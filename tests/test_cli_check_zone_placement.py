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


def test_cli_check_zone_placement_compatibility_and_capacity(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_check_zone_placement.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Placement", location="M?d?a"))
    z_fert = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-FERT-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    z_herb = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-HERB-1",
            compatible_product_types=["herbicide"],
            max_capacity_kg=2000.0,
        )
    )
    prod_fert = prod_repo.save(
        Product(id=None, sku="NPK-PLC", name="NPK Placement", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=30)

    # Charge actuelle sur z_fert : 700.0 kg -> reste 300.0 kg
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod_fert.id,
            zone_id=z_fert.id,
            batch_code="LOT-PLC-1",
            quantity=700.0,
            reserved_quantity=50.0,
            expires_at=exp,
        )
    )

    assert z_fert.id is not None and z_herb.id is not None
    engine.dispose()

    # 250 kg de fertilizer : compatible avec Z-FERT-1 (reste 300 kg), incompatible avec Z-HERB-1
    res_ok = runner.invoke(
        app,
        [
            "check-zone-placement",
            "--db",
            db_str,
            "--sku",
            "NPK-PLC",
            "--quantity-kg",
            "250",
            "--json",
        ],
    )
    assert res_ok.exit_code == 0, res_ok.output
    data_ok = json.loads(res_ok.output)
    assert int(data_ok["eligible_zone_count"]) == 1
    by_code = {row["code"]: row for row in data_ok["zones"]}
    assert by_code["Z-FERT-1"]["compatible"] is True
    assert by_code["Z-FERT-1"]["has_capacity"] is True
    assert by_code["Z-FERT-1"]["can_place"] is True
    assert float(by_code["Z-FERT-1"]["remaining_capacity_kg"]) == pytest.approx(300.0)
    assert by_code["Z-HERB-1"]["compatible"] is False
    assert by_code["Z-HERB-1"]["can_place"] is False

    # 350 kg de fertilizer : d?passe la capacit? restante de Z-FERT-1 (300 kg) -> aucune zone ?ligible
    res_over = runner.invoke(
        app,
        [
            "check-zone-placement",
            "--db",
            db_str,
            "--sku",
            "NPK-PLC",
            "--quantity-kg",
            "350",
            "--fail-on-incompatible",
            "--json",
        ],
    )
    assert res_over.exit_code == 1

    res_txt = runner.invoke(
        app,
        ["check-zone-placement", "--db", db_str, "--sku", "NPK-PLC", "--quantity-kg", "200"],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "Z-FERT-1" in res_txt.output

    missing_res = runner.invoke(
        app,
        ["check-zone-placement", "--db", db_str, "--sku", "SKU-INCONNU", "--quantity-kg", "50"],
    )
    assert missing_res.exit_code != 0
