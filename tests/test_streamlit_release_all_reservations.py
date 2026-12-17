from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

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
from n_logi_pro.ui_streamlit import release_batch_reservations_action


def _build_service(db_file: Path) -> tuple[StockService, StockBatchRepositoryImpl]:
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    mov_repo = StockMovementRepositoryImpl(db_str)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    service = StockService(
        warehouse_repo=wh_repo,
        zone_repo=zone_repo,
        product_repo=prod_repo,
        batch_repo=batch_repo,
        movement_repo=mov_repo,
    )
    return service, batch_repo


def test_streamlit_release_all_reservations_action_clears_reservations(tmp_path: Path) -> None:
    service, batch_repo = _build_service(tmp_path / "ui_release_res.db")
    wh = service.warehouse_repo.save(Warehouse(id=None, name="D?p?t UI R?s", location="M?d?a"))
    zone = service.zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-RES",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1500.0,
        )
    )
    prod = service.product_repo.save(
        Product(id=None, sku="SOP-50", name="Sulfate de potasse", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-UI-RES-1",
            quantity=60.0,
            reserved_quantity=22.5,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
    )

    assert batch.id is not None
    outcome = release_batch_reservations_action(service, int(batch.id))
    assert float(outcome["released_quantity"]) == pytest.approx(22.5)
    assert float(outcome["remaining_reserved"]) == pytest.approx(0.0)

    reloaded = batch_repo.get_by_id(int(batch.id))
    assert reloaded is not None
    assert float(reloaded.reserved_quantity or 0.0) == pytest.approx(0.0)

    # Deuxi?me appel : aucune r?servation restante
    second = release_batch_reservations_action(service, int(batch.id))
    assert float(second["released_quantity"]) == pytest.approx(0.0)

    # Identifiant inexistant : l?ve une exception
    with pytest.raises(Exception):
        release_batch_reservations_action(service, 999999)
