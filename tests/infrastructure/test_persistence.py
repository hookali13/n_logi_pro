from __future__ import annotations

import pytest
from sqlalchemy.pool import StaticPool

from n_logi_pro.domain.models import (
    MovementType,
    Product,
    StockBatch,
    StockMovement,
    StorageZone,
    Warehouse,
)
from n_logi_pro.infrastructure.database import create_db_engine, create_session_factory, init_db
from n_logi_pro.infrastructure.repositories import (
    ProductRepository,
    StockBatchRepository,
    StockMovementRepository,
    StorageZoneRepository,
    WarehouseRepository,
)


@pytest.fixture()
def session():
    engine = create_db_engine("sqlite:///:memory:")
    # Pour sqlite:///:memory:, réutiliser la même connexion mémoire sur la session du test
    engine.dispose()
    from sqlalchemy import create_engine, event

    mem_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(mem_engine, "connect")
    def _fk_on(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    init_db(mem_engine)
    SessionLocal = create_session_factory(mem_engine)
    db_session = SessionLocal()
    try:
        yield db_session
        db_session.commit()
    finally:
        db_session.close()
        mem_engine.dispose()


def test_persist_zone_with_json_compatible_types_and_movement(session):
    wh = WarehouseRepository(session).add(Warehouse(id=None, name="Dépôt Mitidja", location="Blida"))
    assert wh.id is not None

    zone_a = StorageZoneRepository(session).add(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-ENGRAIS-01",
            compatible_product_types=["FERTILIZER", "BIO_STIMULANT"],
            max_capacity_kg=5000.0,
        )
    )
    zone_b = StorageZoneRepository(session).add(
        StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-TAMPON-02",
            compatible_product_types=["FERTILIZER"],
            max_capacity_kg=2000.0,
        )
    )

    product = ProductRepository(session).add(
        Product(id=None, sku="NPK-15-15-15", name="Engrais NPK 15-15-15", product_type="FERTILIZER", unit="kg")
    )
    batch = StockBatchRepository(session).add(
        StockBatch(id=None, product_id=product.id, zone_id=zone_a.id, batch_code="LOT-2026-01", quantity=250.0)
    )
    movement = StockMovementRepository(session).add(
        StockMovement(
            id=None,
            batch_id=batch.id,
            movement_type=MovementType.TRANSFER,
            quantity=50.0,
            source_zone_id=zone_a.id,
            target_zone_id=zone_b.id,
            reason="Réapprovisionnement zone tampon",
        )
    )
    session.commit()

    fetched_zone = StorageZoneRepository(session).get(zone_a.id)
    assert fetched_zone is not None
    assert fetched_zone.compatible_product_types == ["FERTILIZER", "BIO_STIMULANT"]

    movements = StockMovementRepository(session).list_by_batch(batch.id)
    assert len(movements) == 1
    assert movements[0].id == movement.id
    assert movements[0].source_zone_id == zone_a.id
    assert movements[0].target_zone_id == zone_b.id
