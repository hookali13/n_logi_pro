from __future__ import annotations

from pathlib import Path

from n_logi_pro.domain.models import StorageZone, Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)


class TestStorageZoneRepository:
    def test_create_zone(self, tmp_path: Path) -> None:
        db_file = str(tmp_path / "zones.db")
        wh_repo = WarehouseRepositoryImpl(db_file)
        Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
        wh = wh_repo.save(Warehouse(id=None, name="WH Zones", location="Medea"))
        assert wh.id is not None

        zone_repo = StorageZoneRepositoryImpl(db_file)
        zone = StorageZone(
            id=None,
            warehouse_id=wh.id,
            code="Z-A1",
            compatible_product_types=["fertilizer", "seed"],
            max_capacity_kg=5000.0,
        )
        saved = zone_repo.save(zone)

        assert saved.id is not None
        assert saved.warehouse_id == wh.id
        assert saved.code == "Z-A1"
        assert saved.compatible_product_types == ["fertilizer", "seed"]
        assert saved.max_capacity_kg == 5000.0

    def test_get_by_code(self, tmp_path: Path) -> None:
        db_file = str(tmp_path / "zones_code.db")
        wh_repo = WarehouseRepositoryImpl(db_file)
        Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
        wh = wh_repo.save(Warehouse(id=None, name="WH Code", location="Blida"))
        assert wh.id is not None

        zone_repo = StorageZoneRepositoryImpl(db_file)
        zone_repo.save(
            StorageZone(id=None, warehouse_id=wh.id, code="Z-COLD", compatible_product_types=["bio"])
        )
        fetched = zone_repo.get_by_code("Z-COLD", warehouse_id=wh.id)

        assert fetched is not None
        assert fetched.warehouse_id == wh.id
        assert zone_repo.get_by_code("Z-COLD", warehouse_id=999999) is None

    def test_delete_zone(self, tmp_path: Path) -> None:
        db_file = str(tmp_path / "zones_del.db")
        wh_repo = WarehouseRepositoryImpl(db_file)
        Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
        wh = wh_repo.save(Warehouse(id=None, name="WH Del", location="Alger"))
        assert wh.id is not None

        zone_repo = StorageZoneRepositoryImpl(db_file)
        created = zone_repo.save(StorageZone(id=None, warehouse_id=wh.id, code="Z-DEL"))
        assert created.id is not None
        assert zone_repo.delete(created.id) is True
        assert zone_repo.get_by_id(created.id) is None
