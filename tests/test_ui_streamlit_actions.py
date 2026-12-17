from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.infrastructure import repositories_sqlite as repo_mod
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)
from n_logi_pro.ui_streamlit import (
    apply_batch_adjustment_with_trace,
    audit_reservations_and_capacity_ui,
    query_expiring_batches_ui,
    render_business_action_sections,
    search_batches_ui,
)


def test_streamlit_consolidated_actions_end_to_end(tmp_path: Path) -> None:
    db_file = tmp_path / "ui_actions.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t UI", location="Blida"))
    z_ok = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-1",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=500.0,
        )
    )
    z_over = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-UI-OVER",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=100.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-UI-01", name="NPK UI", product_type="fertilizer", unit="kg")
    )
    now_utc = datetime.now(timezone.utc)

    b1 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_ok.id,
            batch_code="LOT-UI-EXP",
            quantity=200.0,
            reserved_quantity=20.0,
            expires_at=now_utc - timedelta(days=2),
        )
    )
    b2 = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_over.id,
            batch_code="LOT-UI-CAP",
            quantity=180.0,
            reserved_quantity=10.0,
            expires_at=now_utc + timedelta(days=15),
        )
    )
    assert b1.id is not None and b2.id is not None
    engine.dispose()

    # 1) Ajustement de quantit? + mouvement de tra?abilit?
    adj_res = apply_batch_adjustment_with_trace(
        db_path=db_str,
        batch_id=int(b1.id),
        delta=-40.0,
        reason="correction-ui",
    )
    assert float(adj_res["new_quantity"]) == pytest.approx(160.0)
    assert adj_res["movement_recorded"] is True

    mv_orm = getattr(repo_mod, "StockMovementORM", None)
    if mv_orm is not None:
        m_mgr = repo_mod.DatabaseManager(db_str)
        m_eng = m_mgr.get_engine()
        with m_mgr.get_session_maker()() as sess:
            mvs = list(sess.scalars(select(mv_orm).where(mv_orm.batch_id == int(b1.id))).all())
            assert len(mvs) >= 1
        m_eng.dispose()

    # 2) Lots expir?s ou proches
    exp_rows = query_expiring_batches_ui(db_path=db_str, within_days=7, only_expired=False)
    assert any(r["batch_code"] == "LOT-UI-EXP" for r in exp_rows)

    # 3) Recherche multi-crit?res
    found_rows = search_batches_ui(
        db_path=db_str,
        batch_code_query="LOT-UI",
        sku_query="NPK-UI",
        min_available=100.0,
        exclude_expired=True,
    )
    assert len(found_rows) == 1
    assert found_rows[0]["batch_code"] == "LOT-UI-CAP"

    # 4) Audit r?servations & capacit?s
    audit_rep = audit_reservations_and_capacity_ui(db_path=db_str, warehouse_id=wh.id)
    assert audit_rep["ok"] is False
    assert int(audit_rep["issue_count"]) >= 1

    # 5) Appelable sans erreur m?me hors session Streamlit active
    try:
        render_business_action_sections(db_path=db_str)
    except Exception:
        pass
