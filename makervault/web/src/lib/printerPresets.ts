export type PresetAdapter = "bambu" | "orca" | "prusa";
export const PRESET_ADAPTERS: { id: PresetAdapter; label: string }[] = [
  { id: "bambu", label: "Bambu Studio" }, { id: "orca", label: "OrcaSlicer" }, { id: "prusa", label: "PrusaSlicer" },
];
export type PointMM = { x: number; y: number };
export type PresetGeometry = {
  bed_polygon_mm: PointMM[] | null;
  exclusion_polygons_mm: PointMM[][] | null;
  max_height_mm: number | null;
  nozzle_diameter_mm: number | null;
  source_origin_mm: PointMM | null;
};
export type PresetCandidate = PresetGeometry & {
  schema_version: 1; adapter_id: PresetAdapter; parser_version: string;
  source: { name: string; model: string; variant: string; kind: "system" | "user"; application_version: string; bundle_version: string };
  technology: "fdm" | "unknown";
  provenance: Record<"bed" | "exclusions" | "height" | "nozzle", "source" | "inherited" | "unknown">;
  reasons: string[]; normalized_sha256?: string;
};
export type PrinterPreset = {
  id: string; machine_id: string | null; label: string; current_version: number; archived_at: string | null; machine_available: boolean;
  snapshot: { id: string; version: number; sha256: string; content: {
    schema_version: 1; imported: PresetCandidate; overrides: Partial<PresetGeometry>; effective: PresetGeometry;
    override_actor: string | null; captured_at: string;
  } };
};
export type PresetImport = {
  id: string; state: "pending" | "claimed" | "approved" | "staged" | "committed" | "cancelled";
  adapter_id: PresetAdapter; origin: string; expires_at: number; matching_code: string | null;
  preview: { schema_version: 1; presets: PresetCandidate[] } | null; preview_digest: string | null;
  receipt: PresetReceipt | null; launch_url?: string;
};
export type PresetReceipt = { id: string; presets: { preset_id: string; snapshot_id: string; version: number }[] };
export type PresetCommitSelection = {
  index: number; machine_id: string; label: string; preset_id: string | null; expected_version: number | null; overrides: Partial<PresetGeometry>;
};

// Validate the exact action before assigning an OS protocol URL. Never store it
// in browser storage, history, logs, HTML links or a remotely supplied callback.
export function checkedPresetLaunch(request: PresetImport, origin: string): string {
  if (!request.launch_url || request.launch_url.length > 8192 || request.origin !== origin || !origin.startsWith("https://")) throw new Error("Preset import requires the current HTTPS vault.");
  const u = new URL(request.launch_url), q = u.searchParams;
  let count = 0; q.forEach(() => { count += 1; });
  if (u.protocol !== "makersvault-open:" || u.host !== "import-presets" || u.pathname || u.username || u.password || u.hash || request.launch_url.includes("#") || count !== 4 ||
      q.getAll("v").length !== 1 || q.get("v") !== "1" || q.getAll("endpoint").length !== 1 || q.get("endpoint") !== `${origin}/api/preset-imports/${request.id}` ||
      q.getAll("adapter").length !== 1 || q.get("adapter") !== request.adapter_id || q.getAll("capability").length !== 1 || !/^[a-f0-9]{64}$/.test(q.get("capability") || "") ||
      !/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(request.id) || !PRESET_ADAPTERS.some(a => a.id === request.adapter_id)) throw new Error("Invalid preset import action.");
  return request.launch_url;
}

const geometryKeys = ["bed_polygon_mm", "exclusion_polygons_mm", "max_height_mm", "nozzle_diameter_mm", "source_origin_mm"] as const;
export function parsePresetOverrides(text: string): Partial<PresetGeometry> {
  if (text.length > 100_000) throw new Error("Layout overrides are too large.");
  const value: unknown = JSON.parse(text || "{}");
  if (!value || typeof value !== "object" || Array.isArray(value) || Object.keys(value).some(k => !geometryKeys.includes(k as keyof PresetGeometry))) throw new Error("Overrides may contain only the five layout geometry fields.");
  const point = (p: unknown): p is PointMM => !!p && typeof p === "object" && !Array.isArray(p) && Object.keys(p).sort().join(",") === "x,y" &&
    Object.values(p).every(v => typeof v === "number" && Number.isFinite(v) && Math.abs(v) <= 10000);
  const polygon = (p: unknown) => Array.isArray(p) && p.length >= 3 && p.length <= 256 && p.every(point);
  for (const [key, v] of Object.entries(value)) {
    const valid = key === "bed_polygon_mm" ? polygon(v) : key === "exclusion_polygons_mm" ? Array.isArray(v) && v.length <= 16 && v.every(polygon) :
      key === "source_origin_mm" ? point(v) : typeof v === "number" && Number.isFinite(v) && (key === "nozzle_diameter_mm" ? v >= .05 && v <= 10 : v > 0 && v <= 10000);
    if (!valid) throw new Error(`Invalid ${key}; dimensions must be finite millimetres.`);
  }
  return value as Partial<PresetGeometry>;
}

export function presetDimensions(geometry: PresetGeometry): string {
  const bed = geometry.bed_polygon_mm;
  if (!bed?.length) return "Bed unknown";
  const width = Math.max(...bed.map(p => p.x)) - Math.min(...bed.map(p => p.x));
  const depth = Math.max(...bed.map(p => p.y)) - Math.min(...bed.map(p => p.y));
  return `${width} × ${depth} × ${geometry.max_height_mm ?? "?"} mm · ${geometry.nozzle_diameter_mm ?? "?"} mm nozzle`;
}
