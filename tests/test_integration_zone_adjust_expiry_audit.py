from __future__ import annotations

import inspect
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


def _registered_cmd_names() -> set[str]:
    names: set[str] = set()
    for cmd in getattr(app, "registered_commands", []):
        c_name = getattr(cmd, "name", None)
        if not c_name and getattr(cmd, "callback", None) is not None:
            c_name = getattr(cmd.callback, "__name__", "").replace("_", "-")
        if c_name:
            names.add(str(c_name))
    return names


def _cmd_param_names(cmd_name: str) -> set[str]:
    for cmd in getattr(app, "registered_commands", []):
        c_name = getattr(cmd, "name", None)
        if not c_name and getattr(cmd, "callback", None) is not None:
            c_name = getattr(cmd.callback, "__name__", "").replace("_", "-")
        if c_name == cmd_name and getattr(cmd, "callback", None) is not None:
            return set(inspect.signature(cmd.callback).parameters.keys())
    return set()


def test_integration_zone_placement_adjust_movement_expiry_and_audit(tmp_path: Path) -> None:
    db_file = tmp_path / "integration_e2e.db"
    db_str = str(db_file)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="D?p?t Int?gration", location="Blida"))
    zone_fert = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-INT-FERT",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    zone_seed = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-INT-SEED",
            compatible_product_types=["seed"],
            max_capacity_kg=1000.0,
        )
    )
    prod_fert = prod_repo.save(
        Product(id=None, sku="NPK-INT-01", name="NPK Int?gration", product_type="fertilizer", unit="kg")
    )

    now_utc = datetime.now(timezone.utc)
    batch_active = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod_fert.id,
            zone_id=zone_fert.id,
            batch_code="LOT-INT-ACTIF",
            quantity=400.0,
            reserved_quantity=50.0,
            expires_at=now_utc + timedelta(days=25),
        )
    )
    batch_exp = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod_fert.id,
            zone_id=zone_fert.id,
            batch_code="LOT-INT-EXP",
            quantity=120.0,
            reserved_quantity=0.0,
            expires_at=now_utc - timedelta(days=3),
        )
    )
    assert wh.id is not None and zone_fert.id is not None and zone_seed.id is not None
    assert prod_fert.id is not None and batch_active.id is not None and batch_exp.id is not None
    engine.dispose()

    cmd_names = _registered_cmd_names()

    # 1) V?rification de placement en zone (compatible vs incompatible)
    assert "check-zone-placement" in cmd_names
    z_params = _cmd_param_names("check-zone-placement")
    ok_args = ["check-zone-placement", "--db", db_str]
    if "zone_id" in z_params:
        ok_args.extend(["--zone-id", str(zone_fert.id)])
    elif "zone_code" in z_params:
        ok_args.extend(["--zone-code", "Z-INT-FERT"])
    if "product_id" in z_params:
        ok_args.extend(["--product-id", str(prod_fert.id)])
    elif "sku" in z_params:
        ok_args.extend(["--sku", "NPK-INT-01"])
    if "quantity" in z_params:
        ok_args.extend(["--quantity", "100"])
    if "as_json" in z_params:
        ok_args.append("--json")

    res_place_ok = runner.invoke(app, ok_args)
    assert res_place_ok.exit_code == 0, res_place_ok.output

    bad_args = ["check-zone-placement", "--db", db_str]
    if "zone_id" in z_params:
        bad_args.extend(["--zone-id", str(zone_seed.id)])
    elif "zone_code" in z_params:
        bad_args.extend(["--zone-code", "Z-INT-SEED"])
    if "product_id" in z_params:
        bad_args.extend(["--product-id", str(prod_fert.id)])
    elif "sku" in z_params:
        bad_args.extend(["--sku", "NPK-INT-01"])
    if "quantity" in z_params:
        bad_args.extend(["--quantity", "100"])

    res_place_bad = runner.invoke(app, bad_args)
    assert res_place_bad.exit_code != 0 or "incompatible" in res_place_bad.output.lower()

    # 2) Ajustement de quantit? + tra?abilit? mouvement
    assert "adjust-batch-quantity" in cmd_names
    adj_params = _cmd_param_names("adjust-batch-quantity")
    adj_args = ["adjust-batch-quantity", "--db", db_str, "--batch-id", str(batch_active.id)]
    if "delta" in adj_params:
        adj_args.extend(["--delta", "-50"])
    elif "new_quantity" in adj_params:
        adj_args.extend(["--new-quantity", "350"])
    if "reason" in adj_params:
        adj_args.extend(["--reason", "integration-test-adj"])

    res_adj = runner.invoke(app, adj_args)
    assert res_adj.exit_code == 0, res_adj.output
    assert float(batch_repo.get_by_id(int(batch_active.id)).quantity) == pytest.approx(350.0)

    mv_orm = getattr(repo_mod, "StockMovementORM", None)
    if mv_orm is not None:
        m_mgr = repo_mod.DatabaseManager(db_str)
        m_eng = m_mgr.get_engine()
        with m_mgr.get_session_maker()() as sess:
            mvs = list(sess.scalars(select(mv_orm).where(mv_orm.batch_id == int(batch_active.id))).all())
            assert len(mvs) >= 1
        m_eng.dispose()

    # 3) P?remption (expiring-batches)
    assert "expiring-batches" in cmd_names
    exp_params = _cmd_param_names("expiring-batches")
    exp_args = ["expiring-batches", "--db", db_str]
    if "within_days" in exp_params:
        exp_args.extend(["--within-days", "7"])
    if "warehouse_id" in exp_params:
        exp_args.extend(["--warehouse-id", str(wh.id)])
    if "as_json" in exp_params:
        exp_args.append("--json")

    res_exp = runner.invoke(app, exp_args)
    assert res_exp.exit_code == 0, res_exp.output
    if "--json" in exp_args:
        exp_payload = json.loads(res_exp.output)
        assert isinstance(exp_payload, dict)
        assert "batches" in exp_payload
        exp_serialized = json.dumps(exp_payload, ensure_ascii=False)
        assert "LOT-INT-ACTIF" not in exp_serialized

    # 4) Audit d'entrep?t
    audit_ran = False
    for audit_cmd in ("audit-warehouse-integrity", "audit-reservations-capacity"):
        if audit_cmd in cmd_names:
            a_params = _cmd_param_names(audit_cmd)
            a_args = [audit_cmd, "--db", db_str]
            if "warehouse_id" in a_params:
                a_args.extend(["--warehouse-id", str(wh.id)])
            res_aud = runner.invoke(app, a_args)
            assert res_aud.exit_code == 0, res_aud.output
            audit_ran = True

    assert audit_ran, "Aucune commande d'audit trouv?e pour la validation finale."
