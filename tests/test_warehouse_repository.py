from __future__ import annotations

from pathlib import Path

from n_logi_pro.domain.models import Warehouse
from n_logi_pro.infrastructure.repositories_sqlite import Base, WarehouseRepositoryImpl


def _make_repo(tmp_path: Path) -> WarehouseRepositoryImpl:
    repo = WarehouseRepositoryImpl(str(tmp_path / "warehouse.db"))
    Base.metadata.create_all(bind=repo.db_manager.get_engine())
    return repo


class TestWarehouseRepository:
    def test_create_and_save_warehouse(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        wh = Warehouse(id=None, name="Entrepot Central", location="Blida")
        saved = repo.save(wh)

        assert saved.id is not None
        assert saved.name == "Entrepot Central"
        assert saved.location == "Blida"

    def test_get_by_id(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        created = repo.save(Warehouse(id=None, name="Entrepot Nord", location="Alger"))
        assert created.id is not None

        fetched = repo.get_by_id(created.id)
        assert fetched is not None
        assert fetched.id == created.id
        assert fetched.name == "Entrepot Nord"
        assert repo.get_by_id(999999) is None

    def test_get_by_name(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        repo.save(Warehouse(id=None, name="Entrepot Est", location="Setif"))
        fetched = repo.get_by_name("Entrepot Est")

        assert fetched is not None
        assert fetched.location == "Setif"
        assert repo.get_by_name("Inconnu") is None

    def test_delete(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        created = repo.save(Warehouse(id=None, name="Entrepot Temp", location="Medea"))
        assert created.id is not None
        assert repo.delete(created.id) is True
        assert repo.get_by_id(created.id) is None
        assert repo.delete(created.id) is False
