from __future__ import annotations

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


def test_cli_safe_delete_warehouse_zone_product_and_batch(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_safe_deletes.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Safe Del CLI", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SD-CLI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="SOP-CLI", name="Sulfate CLI", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-SD-CLI-1",
            quantity=50.0,
            reserved_quantity=10.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
    )

    assert wh.id is not None and zone.id is not None and prod.id is not None and batch.id is not None
    wh_id = str(wh.id)
    zone_id = str(zone.id)
    prod_id = str(prod.id)
    batch_id = str(batch.id)

    # 1. Lot non vide : safe-delete-batch doit ?chouer
    res_batch_blocked = runner.invoke(app, ["safe-delete-batch", batch_id, "--db", db_str])
    assert res_batch_blocked.exit_code != 0

    # Vider et lib?rer les r?servations du lot, puis supprimer en s?curit?
    batch_repo.save(
        StockBatch(
            id=batch.id,
            product_id=batch.product_id,
            zone_id=batch.zone_id,
            batch_code=batch.batch_code,
            quantity=0.0,
            reserved_quantity=0.0,
            expires_at=batch.expires_at,
        )
    )
    res_batch_ok = runner.invoke(app, ["safe-delete-batch", batch_id, "--db", db_str])
    assert res_batch_ok.exit_code == 0, res_batch_ok.output
    assert batch_repo.get_by_id(int(batch.id)) is None

    # 2. Suppression s?curis?e de la zone devenue vide
    res_zone_ok = runner.invoke(app, ["safe-delete-zone", zone_id, "--db", db_str])
    assert res_zone_ok.exit_code == 0, res_zone_ok.output
    assert zone_repo.get_by_id(int(zone.id)) is None

    # 3. Suppression s?curis?e du produit sans lot
    res_prod_ok = runner.invoke(app, ["safe-delete-product", prod_id, "--db", db_str])
    assert res_prod_ok.exit_code == 0, res_prod_ok.output
    assert prod_repo.get_by_id(int(prod.id)) is None

    # 4. Suppression s?curis?e de l'entrep?t sans zone
    res_wh_ok = runner.invoke(app, ["safe-delete-warehouse", wh_id, "--db", db_str])
    assert res_wh_ok.exit_code == 0, res_wh_ok.output
    assert wh_repo.get_by_id(int(wh.id)) is None

    # 5. Identifiants inexistants -> exit_code != 0
    assert runner.invoke(app, ["safe-delete-warehouse", "999999", "--db", db_str]).exit_code != 0
    assert runner.invoke(app, ["safe-delete-zone", "999999", "--db", db_str]).exit_code != 0
    assert runner.invoke(app, ["safe-delete-product", "999999", "--db", db_str]).exit_code != 0
    assert runner.invoke(app, ["safe-delete-batch", "999999", "--db", db_str]).exit_code != 0
