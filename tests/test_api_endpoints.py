from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from n_logi_pro.api.app import app
from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


def test_api_home_health_inventory_and_valuation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / 'api_test.db'
    db_str = str(db_file)
    monkeypatch.setenv('N_LOGI_PRO_DB_PATH', db_str)
    monkeypatch.setenv('SQLITE_DB_PATH', db_str)

    wh_repo = WarehouseRepositoryImpl(db_str)
    zone_repo = StorageZoneRepositoryImpl(db_str)
    prod_repo = ProductRepositoryImpl(db_str)
    batch_repo = StockBatchRepositoryImpl(db_str)
    engine = wh_repo.db_manager.get_engine()
    Base.metadata.create_all(bind=engine)

    wh = wh_repo.save(Warehouse(id=None, name='Depot API', location='Blida'))
    zone = zone_repo.save(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code='Z-API-1',
            compatible_product_types=['fertilizer'],
            max_capacity_kg=2500.0,
        )
    )
    prod = prod_repo.save(
        Product(id=None, sku='NPK-API-01', name='Engrais NPK', product_type='fertilizer', unit='kg')
    )
    batch_repo.save(
        StockBatch(
            id=None,
            product_id=prod.id,
            zone_id=zone.id,
            batch_code='LOT-API-01',
            quantity=300.0,
            reserved_quantity=50.0,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
    )
    engine.dispose()

    client = TestClient(app)

    resp_home = client.get('/')
    assert resp_home.status_code == 200
    assert 'n_logi_pro API' in resp_home.text

    resp_health = client.get('/health')
    assert resp_health.status_code == 200
    assert resp_health.json() == {'status': 'ok'}

    resp_wh = client.get('/inventory/warehouses')
    assert resp_wh.status_code == 200
    wh_data = resp_wh.json()
    assert len(wh_data) == 1
    assert wh_data[0]['name'] == 'Depot API'
    assert wh_data[0]['total_quantity'] == pytest.approx(300.0)
    assert wh_data[0]['available_quantity'] == pytest.approx(250.0)

    resp_val = client.get('/valuation', params={'warehouse_id': int(wh.id), 'unit_price': 80.0, 'currency': 'DZD'})
    assert resp_val.status_code == 200
    val_data = resp_val.json()
    assert val_data['batch_count'] == 1
    assert val_data['currency'] == 'DZD'
    assert val_data['total_value'] == pytest.approx(24000.0)
    assert val_data['available_value'] == pytest.approx(20000.0)

