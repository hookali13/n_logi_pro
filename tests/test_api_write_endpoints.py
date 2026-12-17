from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from n_logi_pro.api.app import app


def test_post_create_warehouse_zone_product_batch_and_reserve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "api_write_test.db"
    monkeypatch.setenv("N_LOGI_PRO_DB_PATH", str(db_file))
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))

    client = TestClient(app)

    r_wh = client.post("/inventory/warehouses", json={"name": "Depot Mitidja", "location": "Blida"})
    assert r_wh.status_code == 201
    wh = r_wh.json()
    assert wh["name"] == "Depot Mitidja"

    r_dup_wh = client.post("/inventory/warehouses", json={"name": "Depot Mitidja", "location": "Blida"})
    assert r_dup_wh.status_code == 409

    r_zone = client.post(
        "/inventory/zones",
        json={
            "warehouse_id": wh["id"],
            "code": "Z-ENGRAIS-1",
            "compatible_product_types": ["fertilizer"],
            "max_capacity_kg": 1000.0,
        },
    )
    assert r_zone.status_code == 201
    zone = r_zone.json()

    r_prod = client.post(
        "/inventory/products",
        json={
            "sku": "UREE-46",
            "name": "Uree 46%",
            "product_type": "fertilizer",
            "unit": "kg",
        },
    )
    assert r_prod.status_code == 201
    prod = r_prod.json()

    r_batch = client.post(
        "/inventory/batches",
        json={
            "product_id": prod["id"],
            "zone_id": zone["id"],
            "batch_code": "LOT-UREE-01",
            "quantity": 400.0,
            "reserved_quantity": 50.0,
        },
    )
    assert r_batch.status_code == 201
    batch = r_batch.json()
    assert batch["available_quantity"] == pytest.approx(350.0)

    r_res = client.post(
        f"/inventory/batches/{batch['id']}/reserve",
        json={"quantity": 120.0},
    )
    assert r_res.status_code == 200
    reserved = r_res.json()
    assert reserved["reserved_quantity"] == pytest.approx(170.0)
    assert reserved["available_quantity"] == pytest.approx(230.0)

    r_over_res = client.post(
        f"/inventory/batches/{batch['id']}/reserve",
        json={"quantity": 500.0},
    )
    assert r_over_res.status_code == 400
