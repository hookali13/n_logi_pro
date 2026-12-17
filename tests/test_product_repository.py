from __future__ import annotations

from pathlib import Path

from n_logi_pro.domain.models import Product
from n_logi_pro.infrastructure.repositories_sqlite import Base, ProductRepositoryImpl


def _make_repo(tmp_path: Path) -> ProductRepositoryImpl:
    repo = ProductRepositoryImpl(str(tmp_path / "products.db"))
    Base.metadata.create_all(bind=repo.db_manager.get_engine())
    return repo


class TestProductRepository:
    def test_create_product(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        prod = Product(
            id=None,
            sku="NPK-20-20",
            name="Engrais NPK",
            product_type="fertilizer",
            unit="kg",
        )
        saved = repo.save(prod)

        assert saved.id is not None
        assert saved.sku == "NPK-20-20"
        assert saved.unit == "kg"

    def test_get_by_sku(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        repo.save(Product(id=None, sku="SEED-01", name="Semence Ble", product_type="seed", unit="kg"))
        fetched = repo.get_by_sku("SEED-01")

        assert fetched is not None
        assert fetched.name == "Semence Ble"
        assert repo.get_by_sku("NOPE") is None

    def test_product_update(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        prod = repo.save(Product(id=None, sku="PHY-01", name="Ancien Nom", product_type="agro", unit="L"))
        assert prod.id is not None
        prod.name = "Nouveau Nom"
        prod.unit = "ml"
        updated = repo.save(prod)

        fetched = repo.get_by_id(updated.id)
        assert fetched is not None
        assert fetched.name == "Nouveau Nom"
        assert fetched.unit == "ml"

    def test_delete_product(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        prod = repo.save(Product(id=None, sku="DEL-01", name="A Supprimer", product_type="misc"))
        assert prod.id is not None
        assert repo.delete(prod.id) is True
        assert repo.get_by_id(prod.id) is None
