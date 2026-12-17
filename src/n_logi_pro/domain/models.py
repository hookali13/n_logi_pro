from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class MovementType(str, Enum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"
    TRANSFER = "TRANSFER"
    ADJUSTMENT = "ADJUSTMENT"


@dataclass
class Warehouse:
    id: int | None
    name: str
    location: str = ""


@dataclass
class StorageZone:
    id: int | None
    warehouse_id: int
    code: str
    compatible_product_types: list[str] = field(default_factory=list)
    max_capacity_kg: float | None = None


@dataclass
class Product:
    id: int | None
    sku: str
    name: str
    product_type: str
    unit: str = "kg"


@dataclass
class StockBatch:
    id: int | None
    product_id: int
    zone_id: int
    batch_code: str
    quantity: float
    expires_at: datetime | None = None
    reserved_quantity: float = 0.0

    @property
    def available_quantity(self) -> float:
        return max(0.0, float(self.quantity) - float(self.reserved_quantity))


@dataclass
class StockMovement:
    id: int | None
    batch_id: int
    movement_type: MovementType
    quantity: float
    source_zone_id: int | None = None
    target_zone_id: int | None = None
    reason: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
