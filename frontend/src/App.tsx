import { useEffect, useMemo, useState } from "react";
import { faker } from "@faker-js/faker";
import ExcelJS from "exceljs";
import {
  api,
  type BatchStock,
  type ProductOut,
  type StockMovementOut,
  type StorageZoneOut,
  type ValuationReport,
  type WarehouseSummary,
} from "./api";

type ExpiryStatus = "expired" | "soon" | "ok" | "none";

interface ZoneBreakdownRow {
  key: string;
  warehouseId: number | null;
  warehouseName: string;
  zoneId: number | null;
  zoneCode: string;
  batchCount: number;
  totalQty: number;
  reservedQty: number;
  availableQty: number;
  totalValue: number;
  availableValue: number;
}

function getDaysRemaining(expiresAt?: string | null): number | null {
  if (!expiresAt) return null;
  const target = new Date(expiresAt).getTime();
  if (Number.isNaN(target)) return null;
  return Math.ceil((target - Date.now()) / (1000 * 60 * 60 * 24));
}

function getExpiryStatus(expiresAt: string | null | undefined, alertDays: number): ExpiryStatus {
  const days = getDaysRemaining(expiresAt);
  if (days === null) return "none";
  if (days < 0) return "expired";
  if (days <= alertDays) return "soon";
  return "ok";
}

function sanitizeCell(value: unknown): string | number {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  const str = value == null ? "" : String(value);
  return /^[=+\-@]/.test(str) ? `'${str}` : str;
}

function escapeCsvCell(value: unknown, delimiter = ";"): string {
  const str = value == null ? "" : String(value);
  const safe = /^[=+\-@]/.test(str) ? `'${str}` : str;
  const escaped = safe.replace(/"/g, '""');
  const needsQuotes =
    safe.includes('"') || safe.includes("\r") || safe.includes("\n") || safe.includes(delimiter);
  return needsQuotes ? `"${escaped}"` : safe;
}

function downloadTextFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob(["\uFEFF", content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function downloadBufferFile(filename: string, buffer: ArrayBuffer, mimeType: string) {
  const blob = new Blob([buffer], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function toCsv(rows: Record<string, unknown>[], delimiter = ";"): string {
  if (rows.length === 0) return "";
  const headers = Object.keys(rows[0]);
  return [
    `sep=${delimiter}`,
    headers.map((h) => escapeCsvCell(h, delimiter)).join(delimiter),
    ...rows.map((row) => headers.map((h) => escapeCsvCell(row[h], delimiter)).join(delimiter)),
  ].join("\r\n");
}

function styleBanner(
  ws: ExcelJS.Worksheet,
  lastColLetter: string,
  title: string,
  subtitle: string
) {
  ws.mergeCells(`A1:${lastColLetter}1`);
  const titleCell = ws.getCell("A1");
  titleCell.value = title;
  titleCell.font = { name: "Calibri", size: 14, bold: true, color: { argb: "FFFFFFFF" } };
  titleCell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF0F172A" } };
  titleCell.alignment = { vertical: "middle", horizontal: "left" };
  ws.getRow(1).height = 28;

  ws.mergeCells(`A2:${lastColLetter}2`);
  const subCell = ws.getCell("A2");
  subCell.value = subtitle;
  subCell.font = { name: "Calibri", size: 10, italic: true, color: { argb: "FFE2E8F0" } };
  subCell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF1E293B" } };
  subCell.alignment = { vertical: "middle", horizontal: "left" };
  ws.getRow(2).height = 20;
  ws.getRow(3).height = 8;
}

function styleTableHeaders(
  ws: ExcelJS.Worksheet,
  headers: string[],
  numericFromCol: number,
  fillArgb = "FF0369A1"
) {
  const headerRow = ws.getRow(4);
  headerRow.height = 24;
  headers.forEach((h, idx) => {
    const colNum = idx + 1;
    const cell = headerRow.getCell(colNum);
    cell.value = h;
    cell.font = { name: "Calibri", size: 11, bold: true, color: { argb: "FFFFFFFF" } };
    cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: fillArgb } };
    cell.alignment = {
      vertical: "middle",
      horizontal: colNum >= numericFromCol ? "right" : "center",
      wrapText: true,
    };
    cell.border = {
      top: { style: "thin", color: { argb: "FF0284C7" } },
      bottom: { style: "medium", color: { argb: "FF0C4A6E" } },
      left: { style: "thin", color: { argb: "FF0284C7" } },
      right: { style: "thin", color: { argb: "FF0284C7" } },
    };
  });
}

function addTotalRow(
  ws: ExcelJS.Worksheet,
  labelCellValue: string,
  countText: string,
  sumCols: number[],
  totalColsCount: number
) {
  const totalRowNum = ws.rowCount + 1;
  const dataEndRow = Math.max(5, totalRowNum - 1);
  const totalRow = ws.getRow(totalRowNum);
  totalRow.height = 22;
  totalRow.getCell(1).value = labelCellValue;
  totalRow.getCell(2).value = countText;

  for (const colIdx of sumCols) {
    const colLetter = ws.getColumn(colIdx).letter;
    const cell = totalRow.getCell(colIdx);
    cell.value = { formula: `SUM(${colLetter}5:${colLetter}${dataEndRow})` };
    cell.numFmt = "#,##0.00";
    cell.alignment = { vertical: "middle", horizontal: "right" };
  }

  for (let colIdx = 1; colIdx <= totalColsCount; colIdx++) {
    const cell = totalRow.getCell(colIdx);
    cell.font = { name: "Calibri", size: 11, bold: true, color: { argb: "FF0F172A" } };
    cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFDBEAFE" } };
    cell.border = {
      top: { style: "medium", color: { argb: "FF3B82F6" } },
      bottom: { style: "double", color: { argb: "FF1E3A8A" } },
      left: { style: "thin", color: { argb: "FF93C5FD" } },
      right: { style: "thin", color: { argb: "FF93C5FD" } },
    };
    if (colIdx <= 2) {
      cell.alignment = { vertical: "middle", horizontal: "center" };
    }
  }
}

async function exportStyledBatchesXlsx(params: {
  batches: BatchStock[];
  warehouses: WarehouseSummary[];
  zoneBreakdown: ZoneBreakdownRow[];
  movements: StockMovementOut[];
  unitPrice: number;
  currency: string;
  alertDays: number;
}) {
  const { batches, warehouses, zoneBreakdown, movements, unitPrice, currency, alertDays } = params;
  const wb = new ExcelJS.Workbook();
  wb.creator = "n_logi_pro";
  wb.created = new Date();
  const stampText = new Date().toLocaleString("fr-FR");

  // Onglet 1 : Lots en stock
  const wsLots = wb.addWorksheet("Lots en stock", {
    views: [{ state: "frozen", ySplit: 4 }],
  });
  styleBanner(
    wsLots,
    "L",
    `n_logi_pro — Etat des lots et valorisation (${currency})`,
    `Genere le ${stampText} — Seuil alerte expiration : ${alertDays} jours`
  );
  const lotHeaders = [
    "ID Lot",
    "Code Lot",
    "Entrepot #",
    "Zone",
    "SKU",
    "Produit",
    "Expiration",
    "Quantite Totale",
    "Reserve",
    "Disponible",
    `Valeur Totale (${currency})`,
    `Valeur Dispo (${currency})`,
  ];
  styleTableHeaders(wsLots, lotHeaders, 8, "FF0369A1");

  batches.forEach((b, rowIndex) => {
    const expDate = b.expires_at ? new Date(b.expires_at) : null;
    const expLabel =
      expDate && !Number.isNaN(expDate.getTime()) ? expDate.toISOString().slice(0, 10) : "-";
    const days = getDaysRemaining(b.expires_at);
    const st = getExpiryStatus(b.expires_at, alertDays);

    const row = wsLots.addRow([
      b.batch_id ?? "",
      sanitizeCell(b.batch_code),
      b.warehouse_id ?? "",
      sanitizeCell(b.zone_code || "-"),
      sanitizeCell(b.sku ?? "-"),
      sanitizeCell(b.product_name || "-"),
      expLabel,
      Number(b.quantity || 0),
      Number(b.reserved_quantity || 0),
      Number(b.available_quantity || 0),
      Number(b.total_value || 0),
      Number(b.available_value || 0),
    ]);

    const zebraFill =
      rowIndex % 2 === 1
        ? { type: "pattern" as const, pattern: "solid" as const, fgColor: { argb: "FFF8FAFC" } }
        : undefined;

    row.eachCell((cell, colNumber) => {
      cell.font = { name: "Calibri", size: 10, bold: colNumber === 2 || colNumber === 10 };
      if (zebraFill) cell.fill = zebraFill;
      cell.border = {
        top: { style: "thin", color: { argb: "FFE2E8F0" } },
        bottom: { style: "thin", color: { argb: "FFE2E8F0" } },
        left: { style: "thin", color: { argb: "FFE2E8F0" } },
        right: { style: "thin", color: { argb: "FFE2E8F0" } },
      };
      if (colNumber >= 8) {
        cell.alignment = { vertical: "middle", horizontal: "right" };
        cell.numFmt = "#,##0.00";
      } else if (colNumber === 1 || colNumber === 2 || colNumber === 3 || colNumber === 4 || colNumber === 7) {
        cell.alignment = { vertical: "middle", horizontal: "center" };
      } else {
        cell.alignment = { vertical: "middle", horizontal: "left" };
      }
    });

    const expCell = row.getCell(7);
    if (st === "expired") {
      expCell.value = `${expLabel} (${days} j)`;
      expCell.font = { name: "Calibri", size: 10, bold: true, color: { argb: "FF991B1B" } };
      expCell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFFEE2E2" } };
    } else if (st === "soon") {
      expCell.value = `${expLabel} (J-${days})`;
      expCell.font = { name: "Calibri", size: 10, bold: true, color: { argb: "FF92400E" } };
      expCell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFFEF3C7" } };
    }
    row.getCell(10).font = { name: "Calibri", size: 10, bold: true, color: { argb: "FF065F46" } };
  });

  addTotalRow(wsLots, "TOTAL", `${batches.length} lot(s)`, [8, 9, 10, 11, 12], 12);
  [10, 16, 12, 14, 16, 26, 18, 16, 14, 15, 20, 20].forEach((w, i) => {
    wsLots.getColumn(i + 1).width = w;
  });

  // Onglet 2 : Synthese par entrepot
  const wsWh = wb.addWorksheet("Synthese Entrepots", {
    views: [{ state: "frozen", ySplit: 4 }],
  });
  styleBanner(
    wsWh,
    "H",
    `n_logi_pro — Synthese par entrepot (${currency})`,
    `Genere le ${stampText} — Prix unitaire de reference : ${unitPrice} ${currency}`
  );
  styleTableHeaders(
    wsWh,
    [
      "ID",
      "Entrepot",
      "Localisation",
      "Zones",
      "Lots",
      "Quantite Totale",
      "Disponible",
      `Valeur Estimee (${currency})`,
    ],
    4,
    "FF1D4ED8"
  );

  warehouses.forEach((w, idx) => {
    const estVal = Number((w.total_quantity * unitPrice).toFixed(4));
    const row = wsWh.addRow([
      w.id,
      sanitizeCell(w.name),
      sanitizeCell(w.location || "-"),
      Number(w.zone_count || 0),
      Number(w.batch_count || 0),
      Number(w.total_quantity || 0),
      Number(w.available_quantity || 0),
      estVal,
    ]);
    const zebraFill =
      idx % 2 === 1
        ? { type: "pattern" as const, pattern: "solid" as const, fgColor: { argb: "FFF8FAFC" } }
        : undefined;
    row.eachCell((cell, colNum) => {
      cell.font = { name: "Calibri", size: 10, bold: colNum === 2 || colNum === 7 };
      if (zebraFill) cell.fill = zebraFill;
      cell.border = {
        top: { style: "thin", color: { argb: "FFE2E8F0" } },
        bottom: { style: "thin", color: { argb: "FFE2E8F0" } },
        left: { style: "thin", color: { argb: "FFE2E8F0" } },
        right: { style: "thin", color: { argb: "FFE2E8F0" } },
      };
      if (colNum >= 4) {
        cell.alignment = { vertical: "middle", horizontal: "right" };
        cell.numFmt = colNum <= 5 ? "#,##0" : "#,##0.00";
      } else {
        cell.alignment = { vertical: "middle", horizontal: colNum === 1 ? "center" : "left" };
      }
    });
  });

  addTotalRow(wsWh, "TOTAL", `${warehouses.length} entrepot(s)`, [4, 5, 6, 7, 8], 8);
  [8, 26, 18, 12, 12, 18, 18, 22].forEach((w, i) => {
    wsWh.getColumn(i + 1).width = w;
  });

  // Onglet 3 : Valorisation detaillee par zone
  const wsZones = wb.addWorksheet("Valorisation Zones", {
    views: [{ state: "frozen", ySplit: 4 }],
  });
  styleBanner(
    wsZones,
    "H",
    `n_logi_pro — Valorisation detaillee par zone (${currency})`,
    `Genere le ${stampText}`
  );
  styleTableHeaders(
    wsZones,
    [
      "Zone",
      "Entrepot",
      "Lots",
      "Quantite Totale",
      "Reserve",
      "Disponible",
      `Valeur Totale (${currency})`,
      `Valeur Dispo (${currency})`,
    ],
    3,
    "FF4338CA"
  );

  zoneBreakdown.forEach((zr, idx) => {
    const row = wsZones.addRow([
      sanitizeCell(zr.zoneCode),
      sanitizeCell(zr.warehouseName),
      Number(zr.batchCount || 0),
      Number(zr.totalQty || 0),
      Number(zr.reservedQty || 0),
      Number(zr.availableQty || 0),
      Number(zr.totalValue || 0),
      Number(zr.availableValue || 0),
    ]);
    const zebraFill =
      idx % 2 === 1
        ? { type: "pattern" as const, pattern: "solid" as const, fgColor: { argb: "FFF8FAFC" } }
        : undefined;
    row.eachCell((cell, colNum) => {
      cell.font = { name: "Calibri", size: 10, bold: colNum === 1 || colNum === 6 };
      if (zebraFill) cell.fill = zebraFill;
      cell.border = {
        top: { style: "thin", color: { argb: "FFE2E8F0" } },
        bottom: { style: "thin", color: { argb: "FFE2E8F0" } },
        left: { style: "thin", color: { argb: "FFE2E8F0" } },
        right: { style: "thin", color: { argb: "FFE2E8F0" } },
      };
      if (colNum >= 3) {
        cell.alignment = { vertical: "middle", horizontal: "right" };
        cell.numFmt = colNum === 3 ? "#,##0" : "#,##0.00";
      } else {
        cell.alignment = { vertical: "middle", horizontal: colNum === 1 ? "center" : "left" };
      }
    });
  });

  addTotalRow(wsZones, "TOTAL", `${zoneBreakdown.length} zone(s)`, [3, 4, 5, 6, 7, 8], 8);
  [16, 28, 12, 16, 14, 16, 20, 20].forEach((w, i) => {
    wsZones.getColumn(i + 1).width = w;
  });

  // Onglet 4 : Historique des mouvements
  const wsMov = wb.addWorksheet("Historique Mouvements", {
    views: [{ state: "frozen", ySplit: 4 }],
  });
  styleBanner(
    wsMov,
    "F",
    "n_logi_pro — Historique des mouvements de stock",
    `Genere le ${stampText}`
  );
  styleTableHeaders(
    wsMov,
    ["#", "Lot", "Type", "Quantite", "Motif", "Date (UTC)"],
    4,
    "FF0F766E"
  );

  movements.forEach((m, idx) => {
    const row = wsMov.addRow([
      m.id,
      sanitizeCell(m.batch_code || `#${m.batch_id}`),
      sanitizeCell(m.movement_type),
      Number(m.quantity || 0),
      sanitizeCell(m.reason || "-"),
      sanitizeCell(m.created_at),
    ]);
    const zebraFill =
      idx % 2 === 1
        ? { type: "pattern" as const, pattern: "solid" as const, fgColor: { argb: "FFF8FAFC" } }
        : undefined;
    row.eachCell((cell, colNum) => {
      cell.font = { name: "Calibri", size: 10, bold: colNum === 2 || colNum === 3 };
      if (zebraFill) cell.fill = zebraFill;
      cell.border = {
        top: { style: "thin", color: { argb: "FFE2E8F0" } },
        bottom: { style: "thin", color: { argb: "FFE2E8F0" } },
        left: { style: "thin", color: { argb: "FFE2E8F0" } },
        right: { style: "thin", color: { argb: "FFE2E8F0" } },
      };
      if (colNum === 4) {
        cell.alignment = { vertical: "middle", horizontal: "right" };
        cell.numFmt = "#,##0.00";
      } else if (colNum === 1 || colNum === 2 || colNum === 3) {
        cell.alignment = { vertical: "middle", horizontal: "center" };
      } else {
        cell.alignment = { vertical: "middle", horizontal: "left" };
      }
    });
  });

  addTotalRow(wsMov, "TOTAL", `${movements.length} mvt(s)`, [4], 6);
  [10, 18, 16, 16, 36, 28].forEach((w, i) => {
    wsMov.getColumn(i + 1).width = w;
  });

  const stamp = new Date().toISOString().slice(0, 10);
  const outBuf = await wb.xlsx.writeBuffer();
  downloadBufferFile(
    `lots_stock_${stamp}.xlsx`,
    outBuf as ArrayBuffer,
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
  );
}
export default function App() {
  const [warehouses, setWarehouses] = useState<WarehouseSummary[]>([]);
  const [zones, setZones] = useState<StorageZoneOut[]>([]);
  const [products, setProducts] = useState<ProductOut[]>([]);
  const [batches, setBatches] = useState<BatchStock[]>([]);
  const [movements, setMovements] = useState<StockMovementOut[]>([]);
  const [movementBatchFilter, setMovementBatchFilter] = useState<number | null>(null);
  const [valuation, setValuation] = useState<ValuationReport | null>(null);
  const [selectedWh, setSelectedWh] = useState<number | null>(null);
  const [unitPrice, setUnitPrice] = useState<number>(100);
  const [currency, setCurrency] = useState<string>("DZD");

  const [newWhName, setNewWhName] = useState("");
  const [newWhLocation, setNewWhLocation] = useState("");
  const [zoneWhId, setZoneWhId] = useState<string>("");
  const [zoneCode, setZoneCode] = useState("");
  const [zoneTypes, setZoneTypes] = useState("fertilizer");
  const [zoneMaxKg, setZoneMaxKg] = useState("5000");

  const [prodSku, setProdSku] = useState("");
  const [prodName, setProdName] = useState("");
  const [prodType, setProdType] = useState("fertilizer");
  const [prodUnit, setProdUnit] = useState("kg");

  const [batchProductId, setBatchProductId] = useState<string>("");
  const [batchZoneId, setBatchZoneId] = useState<string>("");
  const [batchCode, setBatchCode] = useState("");
  const [batchQty, setBatchQty] = useState("200");
  const [batchReservedQty, setBatchReservedQty] = useState("0");
  const [batchExpiresAt, setBatchExpiresAt] = useState("");

  const [reserveQty, setReserveQty] = useState<Record<number, number>>({});
  const [releaseQty, setReleaseQty] = useState<Record<number, number>>({});

  const [searchQuery, setSearchQuery] = useState("");
  const [productFilter, setProductFilter] = useState("");
  const [zoneFilter, setZoneFilter] = useState("");
  const [expiryFilter, setExpiryFilter] = useState<"all" | "alerts" | "soon" | "expired" | "dated">("all");
  const [alertDays, setAlertDays] = useState<number>(30);

  const [statusMsg, setStatusMsg] = useState<string>("");
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);

  async function refreshAll(
    whId = selectedWh,
    price = unitPrice,
    curr = currency,
    mvBatchId = movementBatchFilter
  ) {
    setLoading(true);
    setErrorMsg("");
    try {
      const [whList, batchList, valReport, mvList] = await Promise.all([
        api.getWarehouses(),
        api.getBatches(whId, price),
        api.getValuation(whId, price, curr),
        api.getMovements(mvBatchId, 50),
      ]);
      setWarehouses(whList);
      setBatches(batchList);
      setValuation(valReport);
      setMovements(mvList);

      if (whList.length > 0 && !zoneWhId) {
        const targetWh = whId != null ? whList.find((w) => w.id === whId) ?? whList[0] : whList[0];
        setZoneWhId(String(targetWh.id));
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Erreur de chargement");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refreshAll();
  }, [selectedWh, unitPrice, currency, movementBatchFilter]);

  useEffect(() => {
    if (selectedWh != null) {
      setZoneWhId(String(selectedWh));
      const matchingZone = zones.find((z) => z.warehouse_id === selectedWh);
      if (matchingZone) setBatchZoneId(String(matchingZone.id));
    }
  }, [selectedWh, zones]);

  const warehouseNameById = useMemo(() => {
    const map = new Map<number, string>();
    for (const w of warehouses) {
      map.set(w.id, w.location ? `${w.name} (${w.location})` : w.name);
    }
    return map;
  }, [warehouses]);

  const productOptions = useMemo(() => {
    const map = new Map<string, string>();
    for (const b of batches) {
      const key = `${b.sku ?? ""}||${b.product_name ?? ""}`;
      if (b.sku || b.product_name) {
        map.set(key, b.sku ? `${b.sku} — ${b.product_name || "Sans nom"}` : b.product_name);
      }
    }
    return Array.from(map.entries()).map(([value, label]) => ({ value, label }));
  }, [batches]);

  const zoneOptions = useMemo(() => {
    const set = new Set<string>();
    for (const b of batches) {
      if (b.zone_code) set.add(b.zone_code);
    }
    return Array.from(set).sort();
  }, [batches]);

  const alertBatches = useMemo(() => {
    return batches.filter((b) => {
      const st = getExpiryStatus(b.expires_at, alertDays);
      return st === "expired" || st === "soon";
    });
  }, [batches, alertDays]);

  const filteredBatches = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return batches.filter((b) => {
      if (q) {
        const hay = `${b.batch_code} ${b.sku ?? ""} ${b.product_name ?? ""} ${b.zone_code ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (productFilter && `${b.sku ?? ""}||${b.product_name ?? ""}` !== productFilter) return false;
      if (zoneFilter && b.zone_code !== zoneFilter) return false;
      const st = getExpiryStatus(b.expires_at, alertDays);
      if (expiryFilter === "alerts" && st !== "expired" && st !== "soon") return false;
      if (expiryFilter === "soon" && st !== "soon") return false;
      if (expiryFilter === "expired" && st !== "expired") return false;
      if (expiryFilter === "dated" && st === "none") return false;
      return true;
    });
  }, [batches, searchQuery, productFilter, zoneFilter, expiryFilter, alertDays]);

  const zoneBreakdown = useMemo<ZoneBreakdownRow[]>(() => {
    const acc = new Map<string, ZoneBreakdownRow>();
    for (const b of batches) {
      const wid = b.warehouse_id;
      const zid = b.zone_id;
      const zCode = b.zone_code || "-";
      const key = `${wid ?? "none"}::${zid ?? zCode}`;
      const whLabel =
        wid != null ? warehouseNameById.get(wid) ?? `Entrepot #${wid}` : "Entrepot non rattache";

      const existing = acc.get(key) ?? {
        key,
        warehouseId: wid,
        warehouseName: whLabel,
        zoneId: zid,
        zoneCode: zCode,
        batchCount: 0,
        totalQty: 0,
        reservedQty: 0,
        availableQty: 0,
        totalValue: 0,
        availableValue: 0,
      };
      existing.batchCount += 1;
      existing.totalQty = Number((existing.totalQty + (b.quantity || 0)).toFixed(6));
      existing.reservedQty = Number((existing.reservedQty + (b.reserved_quantity || 0)).toFixed(6));
      existing.availableQty = Number((existing.availableQty + (b.available_quantity || 0)).toFixed(6));
      existing.totalValue = Number((existing.totalValue + (b.total_value || 0)).toFixed(4));
      existing.availableValue = Number((existing.availableValue + (b.available_value || 0)).toFixed(4));
      acc.set(key, existing);
    }
    return Array.from(acc.values()).sort((a, b) => b.totalValue - a.totalValue);
  }, [batches, warehouseNameById]);

  const activeCurrency = valuation?.currency ?? currency;

  async function handleExportExcel() {
    try {
      await exportStyledBatchesXlsx({
        batches: filteredBatches,
        warehouses,
        zoneBreakdown,
        movements,
        unitPrice,
        currency: activeCurrency,
        alertDays,
      });
      setStatusMsg(`Export Excel (.xlsx) mis en forme (${filteredBatches.length} lot(s)) telecharge.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Echec de l'export Excel");
    }
  }

  function handleExportValuationJson() {
    const stamp = new Date().toISOString().slice(0, 10);
    const payload = {
      exported_at: new Date().toISOString(),
      selected_warehouse_id: selectedWh,
      unit_price: unitPrice,
      currency: activeCurrency,
      valuation,
      warehouses_summary: warehouses,
      zone_breakdown: zoneBreakdown,
      filtered_batches: filteredBatches,
    };
    downloadTextFile(
      `valorisation_inventaire_${stamp}.json`,
      JSON.stringify(payload, null, 2),
      "application/json;charset=utf-8;"
    );
    setStatusMsg("Rapport de valorisation JSON exporte.");
  }

  function handleExportMovementsCsv() {
    const stamp = new Date().toISOString().slice(0, 10);
    const rows = movements.map((m) => ({
      id: m.id,
      batch_id: m.batch_id,
      batch_code: m.batch_code,
      movement_type: m.movement_type,
      quantity: m.quantity,
      source_zone_id: m.source_zone_id ?? "",
      target_zone_id: m.target_zone_id ?? "",
      reason: m.reason,
      created_at: m.created_at,
    }));
    downloadTextFile(`mouvements_stock_${stamp}.csv`, toCsv(rows, ";"), "text/csv;charset=utf-8;");
    setStatusMsg(`Export CSV des mouvements (${rows.length} ligne(s)) telecharge.`);
  }

  async function handleCreateWarehouse(e: React.FormEvent) {
    e.preventDefault();
    if (!newWhName.trim()) return;
    setErrorMsg("");
    try {
      const created = await api.createWarehouse(newWhName.trim(), newWhLocation.trim());
      setNewWhName("");
      setNewWhLocation("");
      setZoneWhId(String(created.id));
      setStatusMsg(`Entrepot "${created.name}" cree (#${created.id}).`);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Creation d'entrepot impossible");
    }
  }

  async function handleCreateZone(e: React.FormEvent) {
    e.preventDefault();
    const whIdNum = Number(zoneWhId);
    if (!whIdNum || !zoneCode.trim()) {
      setErrorMsg("Selectionne un entrepot et renseigne un code de zone.");
      return;
    }
    setErrorMsg("");
    try {
      const typesList = zoneTypes.split(",").map((t) => t.trim()).filter(Boolean);
      const maxCap = zoneMaxKg.trim() === "" ? null : Number(zoneMaxKg);
      const created = await api.createZone({
        warehouse_id: whIdNum,
        code: zoneCode.trim(),
        compatible_product_types: typesList.length > 0 ? typesList : ["fertilizer"],
        max_capacity_kg: maxCap != null && !Number.isNaN(maxCap) ? maxCap : null,
      });
      setZones((prev) => [...prev, created]);
      setBatchZoneId(String(created.id));
      setZoneCode("");
      setStatusMsg(`Zone ${created.code} (#${created.id}) creee dans l'entrepot #${created.warehouse_id}.`);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Creation de zone impossible");
    }
  }

  async function handleCreateProduct(e: React.FormEvent) {
    e.preventDefault();
    if (!prodSku.trim() || !prodName.trim()) {
      setErrorMsg("Renseigne au moins le SKU et le nom du produit.");
      return;
    }
    setErrorMsg("");
    try {
      const created = await api.createProduct({
        sku: prodSku.trim(),
        name: prodName.trim(),
        product_type: prodType.trim() || "fertilizer",
        unit: prodUnit.trim() || "kg",
      });
      setProducts((prev) => [...prev, created]);
      setBatchProductId(String(created.id));
      setProdSku("");
      setProdName("");
      setStatusMsg(`Produit ${created.sku} — ${created.name} (#${created.id}) cree.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Creation de produit impossible");
    }
  }

  async function handleCreateBatch(e: React.FormEvent) {
    e.preventDefault();
    const prodIdNum = Number(batchProductId);
    const zoneIdNum = Number(batchZoneId);
    const qtyNum = Number(batchQty);
    const resNum = Number(batchReservedQty || 0);
    if (!prodIdNum || !zoneIdNum || !batchCode.trim() || qtyNum <= 0) {
      setErrorMsg("Selectionne un produit et une zone, puis renseigne un code lot et une quantite > 0.");
      return;
    }
    setErrorMsg("");
    try {
      const expiresIso = batchExpiresAt.trim()
        ? new Date(`${batchExpiresAt.trim()}T23:59:59`).toISOString()
        : null;
      const created = await api.createBatch({
        product_id: prodIdNum,
        zone_id: zoneIdNum,
        batch_code: batchCode.trim(),
        quantity: qtyNum,
        reserved_quantity: resNum >= 0 ? resNum : 0,
        expires_at: expiresIso,
      });
      setBatchCode("");
      setBatchReservedQty("0");
      setBatchExpiresAt("");
      setStatusMsg(`Lot ${created.batch_code} (${created.quantity} unites) ajoute sur la zone #${created.zone_id}.`);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Creation de lot impossible");
    }
  }

  async function handleReserve(batchId: number | null) {
    if (batchId == null) return;
    const qty = reserveQty[batchId] ?? 10;
    setErrorMsg("");
    try {
      await api.reserveBatch(batchId, qty);
      setStatusMsg(`Reservation de ${qty} enregistree sur le lot #${batchId}.`);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Reservation refusee");
    }
  }

  async function handleRelease(batchId: number | null) {
    if (batchId == null) return;
    const qty = releaseQty[batchId] ?? 10;
    setErrorMsg("");
    try {
      await api.releaseBatch(batchId, qty);
      setStatusMsg(`Liberation de ${qty} enregistree sur le lot #${batchId}.`);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Liberation refusee");
    }
  }

  function resetFilters() {
    setSearchQuery("");
    setProductFilter("");
    setZoneFilter("");
    setExpiryFilter("all");
  }

  async function handleSeedRandomData() {
    setErrorMsg("");
    setStatusMsg("Generation aleatoire en cours...");
    try {
      const suffix = faker.string.alphanumeric({ length: 5 }).toUpperCase();
      const wh = await api.createWarehouse(
        `Entrepot ${faker.location.city()} ${suffix}`,
        faker.location.city()
      );
      const zone = await api.createZone({
        warehouse_id: wh.id,
        code: `Z-${suffix}`,
        compatible_product_types: ["fertilizer"],
        max_capacity_kg: 5000,
      });
      const prod = await api.createProduct({
        sku: `SKU-${suffix}`,
        name: `Engrais ${faker.commerce.productAdjective()}`,
        product_type: "fertilizer",
        unit: "kg",
      });
      const totalQty = faker.number.int({ min: 150, max: 900 });
      const resQty = faker.number.int({ min: 10, max: Math.max(15, Math.floor(totalQty * 0.3)) });
      const expiresAt = faker.date.soon({ days: 45 }).toISOString();

      await api.createBatch({
        product_id: prod.id,
        zone_id: zone.id,
        batch_code: `LOT-${suffix}`,
        quantity: totalQty,
        reserved_quantity: resQty,
        expires_at: expiresAt,
      });

      setZones((prev) => [...prev, zone]);
      setProducts((prev) => [...prev, prod]);
      setZoneWhId(String(wh.id));
      setBatchZoneId(String(zone.id));
      setBatchProductId(String(prod.id));
      setSelectedWh(wh.id);
      setStatusMsg(`Jeu aleatoire cree pour ${wh.name} (lot LOT-${suffix}, ${totalQty} kg).`);
      await refreshAll(wh.id, unitPrice, currency, movementBatchFilter);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Echec de generation aleatoire");
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-6">
      <div className="max-w-6xl mx-auto space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div>
            <h1 className="text-2xl font-bold text-white">n_logi_pro — Tableau de bord Web</h1>
            <p className="text-sm text-slate-400">Inventaire, reservation, liberation, alertes expiration et valorisation</p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              onClick={handleExportExcel}
              className="px-3.5 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-white text-xs font-medium cursor-pointer"
            >
              Export Excel (.xlsx)
            </button>
            <button
              onClick={handleExportValuationJson}
              className="px-3.5 py-2 rounded-lg bg-sky-700 hover:bg-sky-600 text-white text-xs font-medium cursor-pointer"
            >
              Export JSON valorisation
            </button>
            <button
              onClick={handleSeedRandomData}
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium text-sm cursor-pointer"
            >
              + Donnees aleatoires
            </button>
            <button
              onClick={() => refreshAll()}
              className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 text-sm cursor-pointer"
            >
              {loading ? "Actualisation..." : "Actualiser"}
            </button>
          </div>
        </header>

        {statusMsg && (
          <div className="p-3 rounded-lg bg-emerald-950/70 border border-emerald-700 text-emerald-200 text-sm">
            {statusMsg}
          </div>
        )}
        {errorMsg && (
          <div className="p-3 rounded-lg bg-rose-950/70 border border-rose-700 text-rose-200 text-sm">
            {errorMsg}
          </div>
        )}

        <section className="bg-amber-950/30 border border-amber-800/70 rounded-xl p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-amber-300 text-sm">
                Alertes d'expiration ({alertBatches.length})
              </span>
              <span className="text-xs text-slate-400">
                Lots expires ou echeance &le; {alertDays} jours
              </span>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <label className="text-slate-400">Seuil (jours) :</label>
              <input
                type="number"
                min={1}
                max={365}
                value={alertDays}
                onChange={(e) => setAlertDays(Math.max(1, Number(e.target.value) || 30))}
                className="w-16 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-slate-100"
              />
              {alertBatches.length > 0 && (
                <button
                  onClick={() => setExpiryFilter("alerts")}
                  className="px-2.5 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white cursor-pointer"
                >
                  Filtrer les alertes
                </button>
              )}
            </div>
          </div>
          {alertBatches.length > 0 ? (
            <div className="flex flex-wrap gap-2 pt-1">
              {alertBatches.map((b, i) => {
                const days = getDaysRemaining(b.expires_at);
                const isExp = days !== null && days < 0;
                return (
                  <span
                    key={`${b.batch_id ?? b.batch_code}-${i}`}
                    className={`px-2.5 py-1 rounded-md text-xs font-mono border ${
                      isExp
                        ? "bg-rose-950/80 border-rose-700 text-rose-200"
                        : "bg-amber-950/80 border-amber-700 text-amber-200"
                    }`}
                  >
                    {b.batch_code} ({b.sku || b.product_name || "Lot"}) —{" "}
                    {isExp ? `Expire (${days} j)` : `J-${days}`}
                  </span>
                );
              })}
            </div>
          ) : (
            <p className="text-xs text-slate-400">Aucun lot expire ou proche de l'echeance sur cet horizon.</p>
          )}
        </section>

        <section className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">Lots suivis</div>
            <div className="text-2xl font-semibold mt-1">{valuation?.batch_count ?? 0}</div>
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">Valeur totale</div>
            <div className="text-2xl font-semibold mt-1 text-sky-400">
              {valuation?.total_value ?? 0} {activeCurrency}
            </div>
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <div className="text-xs text-slate-400">Valeur disponible</div>
            <div className="text-2xl font-semibold mt-1 text-emerald-400">
              {valuation?.available_value ?? 0} {activeCurrency}
            </div>
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
            <label className="block text-xs text-slate-400">Entrepot / Prix unitaire / Devise</label>
            <select
              value={selectedWh ?? ""}
              onChange={(e) => setSelectedWh(e.target.value ? Number(e.target.value) : null)}
              className="w-full bg-slate-800 border border-slate-700 rounded px-2 py-1 text-sm"
            >
              <option value="">Tous les entrepots</option>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} ({w.location})
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <input
                type="number"
                min={0}
                value={unitPrice}
                onChange={(e) => setUnitPrice(Number(e.target.value) || 0)}
                className="w-1/2 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-sm"
              />
              <input
                type="text"
                value={currency}
                onChange={(e) => setCurrency(e.target.value || "DZD")}
                className="w-1/2 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-sm"
              />
            </div>
          </div>
        </section>

        <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 font-semibold text-sm">
              Synthese par entrepot
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-800/60 text-slate-300">
                  <tr>
                    <th className="py-2 px-3">Entrepot</th>
                    <th className="py-2 px-3">Zones / Lots</th>
                    <th className="py-2 px-3">Total / Dispo</th>
                    <th className="py-2 px-3">Valeur totale ({activeCurrency})</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {warehouses.map((w) => (
                    <tr key={w.id} className="hover:bg-slate-800/30">
                      <td className="py-2 px-3">
                        <button
                          type="button"
                          onClick={() => setSelectedWh(selectedWh === w.id ? null : w.id)}
                          className="text-left font-medium text-sky-300 hover:underline cursor-pointer"
                        >
                          {w.name}
                        </button>
                        <div className="text-[11px] text-slate-400">{w.location || "-"}</div>
                      </td>
                      <td className="py-2 px-3 font-mono">
                        {w.zone_count} / {w.batch_count}
                      </td>
                      <td className="py-2 px-3 font-mono">
                        {w.total_quantity} /{" "}
                        <span className="text-emerald-400">{w.available_quantity}</span>
                      </td>
                      <td className="py-2 px-3 font-mono text-sky-300">
                        {Number((w.total_quantity * unitPrice).toFixed(2))}
                      </td>
                    </tr>
                  ))}
                  {warehouses.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-4 text-center text-slate-400">
                        Aucun entrepot enregistre.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 font-semibold text-sm">
              Valorisation detaillee par zone
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-800/60 text-slate-300">
                  <tr>
                    <th className="py-2 px-3">Zone / Entrepot</th>
                    <th className="py-2 px-3">Lots</th>
                    <th className="py-2 px-3">Dispo</th>
                    <th className="py-2 px-3">Valeur totale / dispo</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {zoneBreakdown.map((zr) => (
                    <tr key={zr.key} className="hover:bg-slate-800/30">
                      <td className="py-2 px-3">
                        <button
                          type="button"
                          onClick={() =>
                            setZoneFilter(zoneFilter === zr.zoneCode ? "" : zr.zoneCode)
                          }
                          className="font-mono text-indigo-300 hover:underline cursor-pointer"
                        >
                          {zr.zoneCode}
                        </button>
                        <div className="text-[11px] text-slate-400">{zr.warehouseName}</div>
                      </td>
                      <td className="py-2 px-3 font-mono">{zr.batchCount}</td>
                      <td className="py-2 px-3 font-mono text-emerald-400">{zr.availableQty}</td>
                      <td className="py-2 px-3 font-mono">
                        {zr.totalValue} /{" "}
                        <span className="text-emerald-300">{zr.availableValue}</span> {activeCurrency}
                      </td>
                    </tr>
                  ))}
                  {zoneBreakdown.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-4 text-center text-slate-400">
                        Aucune donnee de zone disponible.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <form
          onSubmit={handleCreateWarehouse}
          className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-end gap-3"
        >
          <div className="flex-1 min-w-[200px]">
            <label className="block text-xs text-slate-400 mb-1">Nom de l'entrepot</label>
            <input
              type="text"
              value={newWhName}
              onChange={(e) => setNewWhName(e.target.value)}
              placeholder="Ex: Depot Mitidja Nord"
              className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <div className="flex-1 min-w-[180px]">
            <label className="block text-xs text-slate-400 mb-1">Localisation</label>
            <input
              type="text"
              value={newWhLocation}
              onChange={(e) => setNewWhLocation(e.target.value)}
              placeholder="Ex: Blida"
              className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-sm font-medium cursor-pointer"
          >
            Creer entrepot
          </button>
        </form>

        <section className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <form
            onSubmit={handleCreateZone}
            className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3"
          >
            <h2 className="text-sm font-semibold text-white">1. Nouvelle zone de stockage</h2>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Entrepot</label>
              <select
                value={zoneWhId}
                onChange={(e) => setZoneWhId(e.target.value)}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              >
                <option value="">Choisir un entrepot...</option>
                {warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    #{w.id} — {w.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Code zone</label>
                <input
                  type="text"
                  value={zoneCode}
                  onChange={(e) => setZoneCode(e.target.value)}
                  placeholder="Ex: Z-A01"
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Capacite max (kg)</label>
                <input
                  type="number"
                  min={0}
                  value={zoneMaxKg}
                  onChange={(e) => setZoneMaxKg(e.target.value)}
                  placeholder="5000"
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Types compatibles (separes par virgule)</label>
              <input
                type="text"
                value={zoneTypes}
                onChange={(e) => setZoneTypes(e.target.value)}
                placeholder="fertilizer, biostimulant"
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              className="w-full px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer"
            >
              Creer zone
            </button>
          </form>

          <form
            onSubmit={handleCreateProduct}
            className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3"
          >
            <h2 className="text-sm font-semibold text-white">2. Nouveau produit</h2>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs text-slate-400 mb-1">SKU</label>
                <input
                  type="text"
                  value={prodSku}
                  onChange={(e) => setProdSku(e.target.value)}
                  placeholder="Ex: NPK-202020"
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Unite</label>
                <input
                  type="text"
                  value={prodUnit}
                  onChange={(e) => setProdUnit(e.target.value)}
                  placeholder="kg, L..."
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Designation produit</label>
              <input
                type="text"
                value={prodName}
                onChange={(e) => setProdName(e.target.value)}
                placeholder="Ex: Engrais foliaire NPK"
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Type produit</label>
              <input
                type="text"
                value={prodType}
                onChange={(e) => setProdType(e.target.value)}
                placeholder="fertilizer"
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              className="w-full px-4 py-2 rounded-lg bg-violet-600 hover:bg-violet-500 text-white text-sm font-medium cursor-pointer"
            >
              Creer produit
            </button>
          </form>

          <form
            onSubmit={handleCreateBatch}
            className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3"
          >
            <h2 className="text-sm font-semibold text-white">3. Nouveau lot en stock</h2>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Produit</label>
              <select
                value={batchProductId}
                onChange={(e) => setBatchProductId(e.target.value)}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              >
                <option value="">Choisir un produit...</option>
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    #{p.id} — {p.sku} ({p.name})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Zone de stockage</label>
              <select
                value={batchZoneId}
                onChange={(e) => setBatchZoneId(e.target.value)}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              >
                <option value="">Choisir une zone...</option>
                {zones.map((z) => (
                  <option key={z.id} value={z.id}>
                    #{z.id} — {z.code} (Entrepot #{z.warehouse_id})
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Code lot</label>
                <input
                  type="text"
                  value={batchCode}
                  onChange={(e) => setBatchCode(e.target.value)}
                  placeholder="LOT-001"
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Quantite</label>
                <input
                  type="number"
                  min={1}
                  value={batchQty}
                  onChange={(e) => setBatchQty(e.target.value)}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Reserve</label>
                <input
                  type="number"
                  min={0}
                  value={batchReservedQty}
                  onChange={(e) => setBatchReservedQty(e.target.value)}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-2 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Date d'expiration (optionnel)</label>
              <input
                type="date"
                value={batchExpiresAt}
                onChange={(e) => setBatchExpiresAt(e.target.value)}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              className="w-full px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-medium cursor-pointer"
            >
              Ajouter lot
            </button>
          </form>
        </section>

        <section className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold">
                Lots en stock ({filteredBatches.length} / {batches.length})
              </span>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleExportExcel}
                  className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-xs text-white cursor-pointer"
                >
                  Exporter Excel (.xlsx)
                </button>
                <button
                  onClick={resetFilters}
                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 cursor-pointer"
                >
                  Reinitialiser filtres
                </button>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Recherche lot, SKU, produit..."
                className="bg-slate-800 border border-slate-700 rounded-lg px-3 py-1.5 text-xs"
              />
              <select
                value={productFilter}
                onChange={(e) => setProductFilter(e.target.value)}
                className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
              >
                <option value="">Tous les produits / SKU</option>
                {productOptions.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <select
                value={zoneFilter}
                onChange={(e) => setZoneFilter(e.target.value)}
                className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
              >
                <option value="">Toutes les zones</option>
                {zoneOptions.map((zc) => (
                  <option key={zc} value={zc}>
                    Zone {zc}
                  </option>
                ))}
              </select>
              <select
                value={expiryFilter}
                onChange={(e) =>
                  setExpiryFilter(
                    e.target.value as "all" | "alerts" | "soon" | "expired" | "dated"
                  )
                }
                className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
              >
                <option value="all">Toutes echeances</option>
                <option value="alerts">Alertes (expires + bientot)</option>
                <option value="soon">Expire bientot (&le; {alertDays} j)</option>
                <option value="expired">Deja expires</option>
                <option value="dated">Avec date d'expiration</option>
              </select>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-800/60 text-slate-300">
                <tr>
                  <th className="py-2.5 px-3">Lot</th>
                  <th className="py-2.5 px-3">SKU / Produit</th>
                  <th className="py-2.5 px-3">Zone</th>
                  <th className="py-2.5 px-3">Expiration</th>
                  <th className="py-2.5 px-3">Total</th>
                  <th className="py-2.5 px-3">Reserve</th>
                  <th className="py-2.5 px-3">Disponible</th>
                  <th className="py-2.5 px-3">Valeur</th>
                  <th className="py-2.5 px-3">Reserver</th>
                  <th className="py-2.5 px-3">Liberer</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {filteredBatches.map((b, idx) => {
                  const bid = b.batch_id;
                  const days = getDaysRemaining(b.expires_at);
                  const st = getExpiryStatus(b.expires_at, alertDays);
                  return (
                    <tr key={bid ?? `${b.batch_code}-${idx}`} className="hover:bg-slate-800/30">
                      <td className="py-2.5 px-3 font-mono text-sky-300">{b.batch_code}</td>
                      <td className="py-2.5 px-3">
                        <span className="font-mono text-xs text-slate-400 mr-2">{b.sku ?? "-"}</span>
                        {b.product_name || "-"}
                      </td>
                      <td className="py-2.5 px-3">{b.zone_code || "-"}</td>
                      <td className="py-2.5 px-3 text-xs">
                        {st === "expired" && (
                          <span className="px-2 py-0.5 rounded bg-rose-950 border border-rose-700 text-rose-200 font-mono">
                            Expire ({days} j)
                          </span>
                        )}
                        {st === "soon" && (
                          <span className="px-2 py-0.5 rounded bg-amber-950 border border-amber-700 text-amber-200 font-mono">
                            J-{days}
                          </span>
                        )}
                        {st === "ok" && (
                          <span className="text-slate-300 font-mono">
                            {b.expires_at ? new Date(b.expires_at).toLocaleDateString("fr-FR") : "-"}
                          </span>
                        )}
                        {st === "none" && <span className="text-slate-500">-</span>}
                      </td>
                      <td className="py-2.5 px-3">{b.quantity}</td>
                      <td className="py-2.5 px-3">{b.reserved_quantity}</td>
                      <td className="py-2.5 px-3 text-emerald-400 font-medium">{b.available_quantity}</td>
                      <td className="py-2.5 px-3">
                        {b.total_value} {activeCurrency}
                      </td>
                      <td className="py-2.5 px-3">
                        {bid != null && (
                          <div className="flex items-center gap-2">
                            <input
                              type="number"
                              min={1}
                              value={reserveQty[bid] ?? 10}
                              onChange={(e) =>
                                setReserveQty((prev) => ({
                                  ...prev,
                                  [bid]: Number(e.target.value) || 1,
                                }))
                              }
                              className="w-16 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs"
                            />
                            <button
                              onClick={() => handleReserve(bid)}
                              className="px-2.5 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs cursor-pointer"
                            >
                              Reserver
                            </button>
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3">
                        {bid != null && (
                          <div className="flex items-center gap-2">
                            <input
                              type="number"
                              min={1}
                              value={releaseQty[bid] ?? 10}
                              onChange={(e) =>
                                setReleaseQty((prev) => ({
                                  ...prev,
                                  [bid]: Number(e.target.value) || 1,
                                }))
                              }
                              className="w-16 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs"
                            />
                            <button
                              onClick={() => handleRelease(bid)}
                              className="px-2.5 py-1 rounded bg-cyan-700 hover:bg-cyan-600 text-white text-xs cursor-pointer"
                            >
                              Liberer
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
                {filteredBatches.length === 0 && (
                  <tr>
                    <td colSpan={10} className="py-6 text-center text-slate-400">
                      Aucun lot ne correspond aux filtres actifs.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
            <span className="font-semibold">Historique des mouvements</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleExportMovementsCsv}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-sky-300 cursor-pointer"
              >
                Exporter CSV
              </button>
              <select
                value={movementBatchFilter ?? ""}
                onChange={(e) =>
                  setMovementBatchFilter(e.target.value ? Number(e.target.value) : null)
                }
                className="bg-slate-800 border border-slate-700 rounded px-2.5 py-1 text-xs text-slate-200"
              >
                <option value="">Tous les lots</option>
                {batches
                  .filter((b) => b.batch_id != null)
                  .map((b) => (
                    <option key={b.batch_id} value={b.batch_id!}>
                      #{b.batch_id} — {b.batch_code}
                    </option>
                  ))}
              </select>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-800/60 text-slate-300">
                <tr>
                  <th className="py-2.5 px-3">#</th>
                  <th className="py-2.5 px-3">Lot</th>
                  <th className="py-2.5 px-3">Type</th>
                  <th className="py-2.5 px-3">Quantite</th>
                  <th className="py-2.5 px-3">Motif</th>
                  <th className="py-2.5 px-3">Date (UTC)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {movements.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-800/30">
                    <td className="py-2.5 px-3 font-mono text-xs text-slate-400">{m.id}</td>
                    <td className="py-2.5 px-3 font-mono text-sky-300">
                      {m.batch_code || `#${m.batch_id}`}
                    </td>
                    <td className="py-2.5 px-3 font-mono text-xs">{m.movement_type}</td>
                    <td className="py-2.5 px-3 font-medium">{m.quantity}</td>
                    <td className="py-2.5 px-3 text-slate-300">{m.reason || "-"}</td>
                    <td className="py-2.5 px-3 text-xs text-slate-400">{m.created_at}</td>
                  </tr>
                ))}
                {movements.length === 0 && (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-slate-400">
                      Aucun mouvement enregistre pour le moment.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
