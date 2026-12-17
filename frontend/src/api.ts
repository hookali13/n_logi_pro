const API_BASE = (import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");

export interface WarehouseSummary {
  id: number;
  name: string;
  location: string;
  zone_count: number;
  batch_count: number;
  total_quantity: number;
  available_quantity: number;
}

export interface BatchStock {
  batch_id: number | null;
  batch_code: string;
  warehouse_id: number | null;
  zone_id: number | null;
  zone_code: string;
  product_id: number | null;
  sku: string | null;
  product_name: string;
  quantity: number;
  reserved_quantity: number;
  available_quantity: number;
  unit_price: number;
  total_value: number;
  available_value: number;
  expires_at?: string | null;
}

export interface ValuationReport {
  warehouse_id: number | null;
  currency: string;
  batch_count: number;
  total_value: number;
  available_value: number;
  batches: BatchStock[];
}

export interface WarehouseOut {
  id: number;
  name: string;
  location: string;
}

export interface StorageZoneOut {
  id: number;
  warehouse_id: number;
  code: string;
  compatible_product_types: string[];
  max_capacity_kg: number | null;
}

export interface ProductOut {
  id: number;
  sku: string;
  name: string;
  product_type: string;
  unit: string;
}

export interface BatchActionOut {
  id: number;
  product_id: number;
  zone_id: number;
  batch_code: string;
  quantity: number;
  reserved_quantity: number;
  available_quantity: number;
  expires_at: string | null;
}

export interface StockMovementOut {
  id: number;
  batch_id: number;
  batch_code: string;
  movement_type: string;
  quantity: number;
  source_zone_id: number | null;
  target_zone_id: number | null;
  reason: string;
  created_at: string;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`HTTP ${res.status}: ${body || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getWarehouses: () => requestJson<WarehouseSummary[]>("/inventory/warehouses"),
  getBatches: (warehouseId?: number | null, unitPrice = 100) => {
    const params = new URLSearchParams({ unit_price: String(unitPrice) });
    if (warehouseId != null) params.set("warehouse_id", String(warehouseId));
    return requestJson<BatchStock[]>(`/inventory/batches?${params.toString()}`);
  },
  getValuation: (warehouseId?: number | null, unitPrice = 100, currency = "DZD") => {
    const params = new URLSearchParams({
      unit_price: String(unitPrice),
      currency,
    });
    if (warehouseId != null) params.set("warehouse_id", String(warehouseId));
    return requestJson<ValuationReport>(`/valuation?${params.toString()}`);
  },
  getMovements: (batchId?: number | null, limit = 50) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (batchId != null) params.set("batch_id", String(batchId));
    return requestJson<StockMovementOut[]>(`/inventory/movements?${params.toString()}`);
  },
  createWarehouse: (name: string, location: string) =>
    requestJson<WarehouseOut>("/inventory/warehouses", {
      method: "POST",
      body: JSON.stringify({ name, location }),
    }),
  createZone: (payload: {
    warehouse_id: number;
    code: string;
    compatible_product_types: string[];
    max_capacity_kg: number | null;
  }) =>
    requestJson<StorageZoneOut>("/inventory/zones", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createProduct: (payload: {
    sku: string;
    name: string;
    product_type: string;
    unit: string;
  }) =>
    requestJson<ProductOut>("/inventory/products", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createBatch: (payload: {
    product_id: number;
    zone_id: number;
    batch_code: string;
    quantity: number;
    reserved_quantity?: number;
    expires_at?: string | null;
  }) =>
    requestJson<BatchActionOut>("/inventory/batches", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  reserveBatch: (batchId: number, quantity: number) =>
    requestJson<BatchActionOut>(`/inventory/batches/${batchId}/reserve`, {
      method: "POST",
      body: JSON.stringify({ quantity }),
    }),
  releaseBatch: (batchId: number, quantity: number, reason = "Liberation de stock reserve") =>
    requestJson<BatchActionOut>(`/inventory/batches/${batchId}/release`, {
      method: "POST",
      body: JSON.stringify({ quantity, reason }),
    }),
};