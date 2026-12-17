from __future__ import annotations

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


def test_cli_transfer_batch_zone_compatibility_dry_run_and_partial(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_transfer_batch_zone.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Transfert", location="Blida"))
    z_src = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-XFER-SRC",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    z_dst = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-XFER-DST",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    z_incompat = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-XFER-SEED",
            compatible_product_types=["seed"],
            max_capacity_kg=3000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-XFER-01", name="NPK Transfert", product_type="fertilizer", unit="kg")
    )
    exp = datetime.now(timezone.utc) + timedelta(days=45)
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_src.id,
            batch_code="LOT-XFER-1",
            quantity=500.0,
            reserved_quantity=50.0,
            expires_at=exp,
        )
    )
    assert batch.id is not None and z_dst.id is not None and z_incompat.id is not None
    engine.dispose()

    # 1) Zone incompatible refus?e
    res_incompat = runner.invoke(
        app,
        [
            "transfer-batch-zone",
            "--db",
            db_str,
            "--batch-id",
            str(batch.id),
            "--target-zone-id",
            str(z_incompat.id),
            "--quantity",
            "100",
        ],
    )
    assert res_incompat.exit_code != 0

    # 2) Dry-run : aucune modification
    res_dry = runner.invoke(
        app,
        [
            "transfer-batch-zone",
            "--db",
            db_str,
            "--batch-code",
            "LOT-XFER-1",
            "--target-zone-code",
            "Z-XFER-DST",
            "--quantity",
            "150",
            "--dry-run",
            "--json",
        ],
    )
    assert res_dry.exit_code == 0, res_dry.output
    data_dry = json.loads(res_dry.output)
    assert data_dry["dry_run"] is True
    assert float(batch_repo.get_by_id(int(batch.id)).quantity) == pytest.approx(500.0)

    # 3) Transfert partiel r?el de 150.0 vers Z-XFER-DST
    res_real = runner.invoke(
        app,
        [
            "transfer-batch-zone",
            "--db",
            db_str,
            "--batch-id",
            str(batch.id),
            "--target-zone-id",
            str(z_dst.id),
            "--quantity",
            "150",
            "--reason",
            "reorganisation-allee",
            "--json",
        ],
    )
    assert res_real.exit_code == 0, res_real.output
    data_real = json.loads(res_real.output)
    assert data_real["movement_recorded"] is True
    assert float(batch_repo.get_by_id(int(batch.id)).quantity) == pytest.approx(350.0)

    mv_orm = getattr(repo_mod, "StockMovementORM", None)
    if mv_orm is not None:
        m_mgr = repo_mod.DatabaseManager(db_str)
        m_eng = m_mgr.get_engine()
        with m_mgr.get_session_maker()() as sess:
            mvs = list(sess.scalars(select(mv_orm).where(mv_orm.batch_id == int(batch.id))).all())
            assert len(mvs) >= 1
        m_eng.dispose()
