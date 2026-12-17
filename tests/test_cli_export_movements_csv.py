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


def test_cli_export_movements_csv_with_warehouse_option(tmp_path: Path) -> None:
    db_file = tmp_path / "cli_movements_csv.db"
    db_str = str(db_file)
    out_csv = tmp_path / "movements.csv"

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t CSV CLI", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-CSV-CLI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=3000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-CSV", name="NPK CSV", product_type="fertilizer", unit="kg")
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-CSV-CLI-1",
            quantity=100.0,
            reserved_quantity=0.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=45),
        )
    )

    assert wh.id is not None
    engine.dispose()

    res = runner.invoke(
        app,
        [
            "export-movements-csv",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh.id),
            "--output",
            str(out_csv),
        ],
    )
    assert res.exit_code == 0, res.output
    assert out_csv.exists()
    content = out_csv.read_text(encoding="utf-8-sig")
    assert len(content.strip()) > 0
