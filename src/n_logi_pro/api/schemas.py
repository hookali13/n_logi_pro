from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class WarehouseCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    location: str = Field(default="", max_length=255)


class WarehouseOut(BaseModel):
    id: int
    name: str
    location: str


class WarehouseSummaryOut(BaseModel):
    id: int
    name: str
    location: str
    zone_count: int = 0
    batch_count: int = 0
    total_quantity: float = 0.0
    available_quantity: float = 0.0


class StorageZoneCreateIn(BaseModel):
    warehouse_id: int = Field(gt=0)
    code: str = Field(min_length=1, max_length=100)
    compatible_product_types: list[str] = Field(default_factory=list)
    max_capacity_kg: float | None = Field(default=None, ge=0.0)


class StorageZoneOut(BaseModel):
    id: int
    warehouse_id: int
    code: str
    compatible_product_types: list[str] = Field(default_factory=list)
    max_capacity_kg: float | None = None


class ProductCreateIn(BaseModel):
    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=255)
    product_type: str = Field(min_length=1, max_length=100)
    unit: str = Field(default="kg", min_length=1, max_length=50)


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    product_type: str
    unit: str


class BatchCreateIn(BaseModel):
    product_id: int = Field(gt=0)
    zone_id: int = Field(gt=0)
    batch_code: str = Field(min_length=1, max_length=100)
    quantity: float = Field(gt=0.0)
    reserved_quantity: float = Field(default=0.0, ge=0.0)
    expires_at: datetime | None = None


class BatchReserveIn(BaseModel):
    quantity: float = Field(gt=0.0)


class BatchReleaseIn(BaseModel):
    quantity: float = Field(gt=0.0)
    reason: str = Field(default="Liberation de stock reserve", max_length=500)


class BatchActionOut(BaseModel):
    id: int
    product_id: int
    zone_id: int
    batch_code: str
    quantity: float
    reserved_quantity: float
    available_quantity: float
    expires_at: datetime | None = None


class BatchStockOut(BaseModel):
    batch_id: int | None = None
    batch_code: str = ""
    warehouse_id: int | None = None
    zone_id: int | None = None
    zone_code: str = ""
    product_id: int | None = None
    sku: str | None = None
    product_name: str = ""
    quantity: float = 0.0
    reserved_quantity: float = 0.0
    available_quantity: float = 0.0
    unit_price: float = 0.0
    total_value: float = 0.0
    available_value: float = 0.0
    expires_at: datetime | None = None


class ValuationReportOut(BaseModel):
    warehouse_id: int | None = None
    currency: str = "DZD"
    batch_count: int = 0
    total_value: float = 0.0
    available_value: float = 0.0
    batches: list[BatchStockOut] = Field(default_factory=list)


class StockMovementOut(BaseModel):
    id: int
    batch_id: int
    batch_code: str = ""
    movement_type: str
    quantity: float
    source_zone_id: int | None = None
    target_zone_id: int | None = None
    reason: str = ""
    created_at: datetime