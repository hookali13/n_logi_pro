from __future__ import annotations
import pytest

from datetime import datetime, timedelta, timezone
from pathlib import Path

from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)
from n_logi_pro.ui_streamlit import (
    batches_to_rows,
    build_stock_service,
    list_batches_for_warehouse,
    list_products,
    list_warehouses,
    list_zones_for_warehouse,
    submit_inbound_form,
    submit_inventory_form,
    submit_outbound_form,
    submit_transfer_form,
)


def test_streamlit_helpers_and_forms_connected_to_stock_service(tmp_path: Path) -> None:
    db_file = tmp_path / "ui_test.db"
    service, wh_repo = build_stock_service(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    zone_repo = StorageZoneRepositoryImpl(str(db_file))
    prod_repo = ProductRepositoryImpl(str(db_file))
    batch_repo = StockBatchRepositoryImpl(str(db_file))

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t UI", location="M?d?a"))
    z1 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    z2 = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-2",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="SOL-01", name="Engrais Sol", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z1.id,
            batch_code="LOT-UI-1",
            quantity=120.0,
            reserved_quantity=20.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=15),
        )
    )

    warehouses = list_warehouses(wh_repo)
    zones = list_zones_for_warehouse(service, int(wh.id))
    products = list_products(service)
    assert len(warehouses) == 1
    assert len(zones) == 2
    assert len(products) == 1

    batches = service.find_batches(zone_id=z1.id, product_id=prod.id)
    rows = batches_to_rows(batches, {int(prod.id): prod})
    assert rows[0]["available_quantity"] == 100.0

    # 1. Formulaire Entr?e
    in_res = submit_inbound_form(
        service=service,
        zone_id=int(z1.id),
        product_id=int(prod.id),
        batch_code="LOT-UI-NEW",
        quantity=50.0,
        reason="Arrivage test",
    )
    assert in_res["ok"] is True

    # 2. Formulaire Sortie
    out_res = submit_outbound_form(
        service=service,
        batch_id=int(batch.id),
        quantity=15.0,
        reason="Sortie test",
    )
    assert out_res["ok"] is True

    # 3. Formulaire Transfert partiel vers Z-UI-2
    tr_res = submit_transfer_form(
        service=service,
        batch_id=int(batch.id),
        target_zone_id=int(z2.id),
        quantity=25.0,
        reason="Transfert test",
    )
    assert tr_res["ok"] is True

    # 4. Formulaire Inventaire physique avec r?gularisation d'?cart
    inv_res = submit_inventory_form(
        service=service,
        batch_id=int(batch.id),
        counted_quantity=75.0,
        reason="Comptage test",
    )
    assert inv_res["ok"] is True
    assert inv_res["data"]["adjusted"] is True

    all_wh_batches = list_batches_for_warehouse(service, int(wh.id))
    assert len(all_wh_batches) == 3

    # V?rification de la gestion propre d'une erreur m?tier (sortie excessive)
    bad_out = submit_outbound_form(
        service=service,
        batch_id=int(batch.id),
        quantity=99999.0,
        reason="Trop grand",
    )
    assert bad_out["ok"] is False

def test_streamlit_fefo_fifo_plan_and_consume(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone
    import pytest
    from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
    from n_logi_pro.infrastructure.repositories_sqlite import (
        Base,
        ProductRepositoryImpl,
        StockBatchRepositoryImpl,
        StorageZoneRepositoryImpl,
    )
    from n_logi_pro.ui_streamlit import (
        build_stock_service,
        consume_fefo_fifo_allocation,
        plan_fefo_fifo_allocation,
    )

    db_file = tmp_path / "ui_fefo_test.db"
    service, wh_repo = build_stock_service(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    zone_repo = StorageZoneRepositoryImpl(str(db_file))
    prod_repo = ProductRepositoryImpl(str(db_file))
    batch_repo = StockBatchRepositoryImpl(str(db_file))

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t FEFO", location="Blida"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-FEFO",
            compatible_product_types=["agro"],
            max_capacity_kg=5000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="PHYTO-01", name="Produit Phyto", product_type="agro", unit="kg")
    )
    now = datetime.now(timezone.utc)
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-EXP-PROCHE",
            quantity=30.0,
            expires_at=now + timedelta(days=4),
        )
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-EXP-LOIN",
            quantity=50.0,
            expires_at=now + timedelta(days=35),
        )
    )

    plan_res = plan_fefo_fifo_allocation(
        service=service,
        product_id=int(prod.id),
        quantity=40.0,
        strategy="fefo",
        zone_id=int(zone.id),
    )
    assert plan_res["ok"] is True
    assert [(r["batch_code"], r["allocated_quantity"]) for r in plan_res["data"]] == [
        ("LOT-EXP-PROCHE", 30.0),
        ("LOT-EXP-LOIN", 10.0),
    ]

    cons_res = consume_fefo_fifo_allocation(
        service=service,
        product_id=int(prod.id),
        quantity=40.0,
        strategy="fefo",
        zone_id=int(zone.id),
        reason="Sortie parcelle FEFO",
    )
    assert cons_res["ok"] is True
    assert len(cons_res["data"]) == 2
    assert cons_res["data"][0]["remaining_quantity"] == pytest.approx(0.0)
    assert cons_res["data"][1]["remaining_quantity"] == pytest.approx(40.0)

def test_streamlit_batch_movement_history_filter(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone
    import pytest
    from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
    from n_logi_pro.infrastructure.repositories_sqlite import (
        Base,
        ProductRepositoryImpl,
        StockBatchRepositoryImpl,
        StorageZoneRepositoryImpl,
    )
    from n_logi_pro.ui_streamlit import (
        build_stock_service,
        fetch_batch_movement_history_rows,
        submit_inbound_form,
        submit_outbound_form,
    )

    db_file = tmp_path / "ui_history_test.db"
    service, wh_repo = build_stock_service(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    zone_repo = StorageZoneRepositoryImpl(str(db_file))
    prod_repo = ProductRepositoryImpl(str(db_file))
    batch_repo = StockBatchRepositoryImpl(str(db_file))

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Hist", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-HIST",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-20", name="Engrais NPK", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-HIST-1",
            quantity=100.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
    )

    in_res = submit_inbound_form(
        service=service,
        zone_id=int(zone.id),
        product_id=int(prod.id),
        batch_code="LOT-HIST-1",
        quantity=25.0,
        reason="R?ception compl?mentaire",
    )
    assert in_res["ok"] is True

    out_res = submit_outbound_form(
        service=service,
        batch_id=int(batch.id),
        quantity=15.0,
        reason="Sortie parcelle A",
    )
    assert out_res["ok"] is True

    all_hist = fetch_batch_movement_history_rows(service=service, batch_id=int(batch.id))
    assert all_hist["ok"] is True
    assert len(all_hist["data"]) >= 2

    out_only = fetch_batch_movement_history_rows(
        service=service, batch_id=int(batch.id), movement_type="outbound"
    )
    assert out_only["ok"] is True
    assert len(out_only["data"]) == 1
    assert out_only["data"][0]["quantity"] == pytest.approx(15.0)

def test_streamlit_safe_delete_batch_zone_and_product(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone
    from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
    from n_logi_pro.infrastructure.repositories_sqlite import (
        Base,
        ProductRepositoryImpl,
        StockBatchRepositoryImpl,
        StorageZoneRepositoryImpl,
    )
    from n_logi_pro.ui_streamlit import (
        build_stock_service,
        submit_safe_delete_batch,
        submit_safe_delete_product,
        submit_safe_delete_zone,
    )

    db_file = tmp_path / "ui_safe_delete.db"
    service, wh_repo = build_stock_service(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())

    zone_repo = StorageZoneRepositoryImpl(str(db_file))
    prod_repo = ProductRepositoryImpl(str(db_file))
    batch_repo = StockBatchRepositoryImpl(str(db_file))

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t S?curit?", location="M?d?a"))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SEC",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=1500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="KCL-00", name="Chlorure de Potassium", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code="LOT-SEC-1",
            quantity=30.0,
            reserved_quantity=0.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=25),
        )
    )

    # Blocage tant que stock actif ou rattachements pr?sents
    assert submit_safe_delete_batch(service, int(batch.id))["ok"] is False
    assert submit_safe_delete_zone(service, int(zone.id))["ok"] is False
    assert submit_safe_delete_product(service, int(prod.id))["ok"] is False

    # Vidage du lot puis suppression lot -> zone -> produit
    batch.quantity = 0.0
    batch_repo.save(batch)

    res_b = submit_safe_delete_batch(service, int(batch.id))
    assert res_b["ok"] is True

    res_z = submit_safe_delete_zone(service, int(zone.id))
    assert res_z["ok"] is True

    res_p = submit_safe_delete_product(service, int(prod.id))
    assert res_p["ok"] is True

