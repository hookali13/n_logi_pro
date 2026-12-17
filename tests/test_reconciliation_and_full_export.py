from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from n_logi_pro.domain.models import MovementType, Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def _setup_reconcile_env(tmp_path: Path):
    db_file = str(tmp_path / "reconcile_export.db")
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    zone_repo = StorageZoneRepositoryImpl(db_file)
    prod_repo = ProductRepositoryImpl(db_file)
    batch_repo = StockBatchRepositoryImpl(db_file)
    mvt_repo = StockMovementRepositoryImpl(db_file)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t S?tif", location="S?tif"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-INV",
            compatible_product_types=["fertilizer", "agro"],
            max_capacity_kg=5000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-20", name="Engrais 20-20-20", product_type="fertilizer", unit="kg")
    )
    now = datetime.now(timezone.utc)
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-INV-01",
            quantity=200.0,
            expires_at=now + timedelta(days=60),
        )
    )
    service = StockService(wh_repo, zone_repo, prod_repo, batch_repo, mvt_repo)
    return service, wh.id, batch


class TestReconciliationAndFullExport:
    def test_reconcile_batch_count_exact_and_discrepancy(self, tmp_path: Path) -> None:
        service, _, batch = _setup_reconcile_env(tmp_path)

        # Comptage identique : aucun ajustement cr??
        no_diff = service.reconcile_batch_count(batch.id, counted_quantity=200.0)
        assert no_diff["adjusted"] is False
        assert no_diff["delta"] == pytest.approx(0.0)
        assert no_diff["movement"] is None

        # ?cart n?gatif de -15.0 kg -> mouvement ADJUSTMENT enregistr?
        diff_res = service.reconcile_batch_count(
            batch.id, counted_quantity=185.0, reason="Inventaire annuel"
        )
        assert diff_res["adjusted"] is True
        assert diff_res["delta"] == pytest.approx(-15.0)
        assert diff_res["counted_quantity"] == pytest.approx(185.0)
        assert diff_res["movement"] is not None
        assert diff_res["movement"].movement_type == MovementType.ADJUSTMENT

        with pytest.raises(ValueError):
            service.reconcile_batch_count(batch.id, counted_quantity=-5.0)

    def test_full_warehouse_snapshot_json_and_movements_csv(self, tmp_path: Path) -> None:
        service, wh_id, batch = _setup_reconcile_env(tmp_path)
        service.reconcile_batch_count(batch.id, counted_quantity=210.0, reason="Surplus constat?")
        service.record_outbound(batch.id, 10.0, reason="Livraison parcelle")

        snap = json.loads(service.export_warehouse_full_snapshot_json(wh_id))
        assert snap["summary"]["warehouse_id"] == wh_id
        assert len(snap["batches"]) == 1
        assert snap["batches"][0]["quantity"] == pytest.approx(200.0)
        assert len(snap["movements"]) == 2

        csv_all = list(csv.DictReader(io.StringIO(service.export_warehouse_movements_csv(wh_id))))
        assert len(csv_all) == 2
        assert all(row["batch_code"] == "LOT-INV-01" for row in csv_all)

        csv_out = list(
            csv.DictReader(
                io.StringIO(service.export_warehouse_movements_csv(wh_id, movement_type=MovementType.OUTBOUND))
            )
        )
        assert len(csv_out) == 1
        assert csv_out[0]["movement_type"] == "OUTBOUND"
