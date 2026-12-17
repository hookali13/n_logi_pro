from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol

from n_logi_pro.domain.models import (
    Warehouse,
    StorageZone,
    Product,
    StockBatch,
    StockMovement,
    MovementType,
)


class WarehouseRepository(Protocol):
    """Interface pour le repository Warehouse."""

    def get_by_id(self, warehouse_id: int) -> Warehouse | None: ...

    def get_by_name(self, name: str) -> Warehouse | None: ...

    def save(self, warehouse: Warehouse) -> None: ...

    def delete(self, warehouse: Warehouse) -> None: ...


class StorageZoneRepository(Protocol):
    """Interface pour le repository StorageZone."""

    def get_by_id(self, zone_id: int) -> StorageZone | None: ...

    def get_by_code(self, code: str) -> StorageZone | None: ...

    def save(self, zone: StorageZone) -> None: ...

    def delete(self, zone: StorageZone) -> None: ...


class ProductRepository(Protocol):
    """Interface pour le repository Product."""

    def get_by_id(self, product_id: int) -> Product | None: ...

    def get_by_sku(self, sku: str) -> Product | None: ...

    def save(self, product: Product) -> None: ...

    def delete(self, product: Product) -> None: ...


class StockBatchRepository(Protocol):
    """Interface pour le repository StockBatch."""

    def get_by_id(self, batch_id: int) -> StockBatch | None: ...

    def save(self, batch: StockBatch) -> None: ...

    def delete(self, batch: StockBatch) -> None: ...


class StockMovementRepository(Protocol):
    """Interface pour le repository StockMovement."""

    def get_by_id(self, movement_id: int) -> StockMovement | None: ...

    def save(self, movement: StockMovement) -> None: ...

    def delete(self, movement: StockMovement) -> None: ...
