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
from n_logi_pro.ui_streamlit import fefo_fifo_action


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


def _sum_batch_quantities(batch_repo: StockBatchRepositoryImpl, product_id: int, batch_ids: list[int]) -> float:
    if hasattr(batch_repo, "list_by_product"):
        batches = list(batch_repo.list_by_product(product_id))
        return sum(float(b.quantity) for b in batches)
    total = 0.0
    for bid in batch_ids:
        loaded = batch_repo.get_by_id(bid)
        if loaded is not None:
            total += float(loaded.quantity)
    return total


def test_streamlit_fefo_fifo_action_plans_and_consumes(tmp_path: Path) -> None:
    service, batch_repo = _build_service(tmp_path / "ui_fefo_fifo.db")
    wh = service.warehouse_repo.save(Warehouse(id=None, name="D?p?t FEFO/FIFO", location="M?d?a"))
    zone = service.zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-FEFO-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=5000.0,
        )
    )
    prod = service.product_repo.save(
        Product(id=None, sku="UREE-FEFO", name="Ur?e FEFO/FIFO", product_type="fertilizer", unit="kg")
    )

    now = datetime.now(timezone.utc)
    batch_soon = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-EXP-SOON",
            quantity=60.0,
            reserved_quantity=0.0,
            expires_at=now + timedelta(days=10),
        )
    )
    batch_later = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-EXP-LATER",
            quantity=100.0,
            reserved_quantity=0.0,
            expires_at=now + timedelta(days=90),
        )
    )

    assert prod.id is not None and batch_soon.id is not None and batch_later.id is not None

    plan_res = fefo_fifo_action(
        service,
        product_id=int(prod.id),
        quantity=40.0,
        strategy="FEFO",
        consume=False,
    )
    assert plan_res["strategy"] == "FEFO"
    assert plan_res["consumed"] is False
    assert plan_res["result"] is not None

    # La planification seule ne modifie pas encore les quantit?s en base
    reloaded_soon = batch_repo.get_by_id(int(batch_soon.id))
    assert reloaded_soon is not None
    assert float(reloaded_soon.quantity) == pytest.approx(60.0)

    consume_res = fefo_fifo_action(
        service,
        product_id=int(prod.id),
        quantity=40.0,
        strategy="FEFO",
        consume=True,
        reason="Sortie test FEFO",
    )
    assert consume_res["consumed"] is True

    total_after = _sum_batch_quantities(
        batch_repo,
        product_id=int(prod.id),
        batch_ids=[int(batch_soon.id), int(batch_later.id)],
    )
    assert total_after == pytest.approx(120.0)

    with pytest.raises(Exception):
        fefo_fifo_action(service, product_id=999999, quantity=10.0, strategy="FEFO")
