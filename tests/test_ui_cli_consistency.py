from __future__ import annotations

import ast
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


def _get_cli_command_names() -> set[str]:
    cli_path = Path(__file__).resolve().parents[1] / "src" / "n_logi_pro" / "cli.py"
    tree = ast.parse(cli_path.read_text(encoding="utf-8"), filename=str(cli_path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr == "command":
                    cmd_name = None
                    if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                        cmd_name = dec.args[0].value
                    else:
                        for kw in dec.keywords:
                            if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                                cmd_name = kw.value.value
                    names.add(cmd_name or node.name.replace("_", "-"))
    return names


def _seed_parity_db(db_file: Path) -> tuple[str, int, int, int, int]:
    db_str = str(db_file)
    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name="Depot Parite", location="Blida"))
    z_src = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-SRC",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    z_dst = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-DST",
            compatible_product_types=["fertilizer"],
            max_capacity_kg=2000.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku="NPK-20-20-20", name="Engrais NPK", product_type="fertilizer", unit="kg")
    )
    batch = batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=z_src.id,
            batch_code="LOT-PAR-01",
            quantity=500.0,
            reserved_quantity=50.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
    )
    engine.dispose()
    return db_str, int(wh.id), int(z_src.id), int(z_dst.id), int(batch.id)


def test_ui_module_parses_and_cli_commands_exist() -> None:
    ui_path = Path(__file__).resolve().parents[1] / "src" / "n_logi_pro" / "ui_streamlit.py"
    assert ui_path.is_file()
    ui_src = ui_path.read_text(encoding="utf-8")
    ast.parse(ui_src, filename=str(ui_path))

    cli_cmds = _get_cli_command_names()
    assert len(cli_cmds) > 0
    for expected in ("warehouse-summary", "export-warehouse-json", "stock-valuation-report"):
        assert expected in cli_cmds, f"Commande CLI attendue absente : {expected}"


def test_cli_summary_and_valuation_match_seeded_quantities(tmp_path: Path) -> None:
    db_str, wh_id, _z_src_id, _z_dst_id, _batch_id = _seed_parity_db(tmp_path / "parity.db")

    res_sum = runner.invoke(
        app,
        ["warehouse-summary", "--db", db_str, "--warehouse-id", str(wh_id), "--json"],
    )
    assert res_sum.exit_code == 0, res_sum.output
    summary_data = json.loads(res_sum.output)

    res_val = runner.invoke(
        app,
        [
            "stock-valuation-report",
            "--db",
            db_str,
            "--warehouse-id",
            str(wh_id),
            "--unit-price",
            "50.0",
            "--json",
        ],
    )
    assert res_val.exit_code == 0, res_val.output
    val_data = json.loads(res_val.output)

    assert int(val_data["batch_count"]) == 1
    assert float(val_data["batches"][0]["quantity"]) == pytest.approx(500.0)
    assert float(val_data["batches"][0]["reserved_quantity"]) == pytest.approx(50.0)
    assert float(val_data["batches"][0]["available_quantity"]) == pytest.approx(450.0)
    assert float(val_data["total_value"]) == pytest.approx(25000.0)
    assert float(val_data["available_value"]) == pytest.approx(22500.0)
    assert isinstance(summary_data, dict)
