import type { PresetGeometry, PrinterPreset } from "./printerPresets";

export type Units = "mm" | "inch";
export type Vector3 = [number, number, number];
export type Bounds = { min: Vector3; max: Vector3 };
export type PlateTransform = { rotation_z_degrees: number; translation_mm: Vector3 };
export type PlateSource = {
  asset_id: string; revision_id: string; sha256: string; bytes: number; filename: string;
  format: "ascii" | "binary"; triangles: number; bounds: Bounds;
};
export type PlateInstance = {
  id: string; source: PlateSource; units: Units; unit_scale: number; units_confirmed: true; transform: PlateTransform | null;
};
export type PlateVerdict = { algorithm: "conservative-bbox-v1"; tolerance_mm: number; valid: boolean; instances: { id: string; reasons: string[] }[] };
export type PlatePreset = {
  id: string; snapshot_id: string; version: number; sha256: string; content: PrinterPreset["snapshot"]["content"];
  machine: { id: string; name: string; category: "fdm_printer"; manufacturer: string | null; model: string | null };
};
export type PlateContent = {
  schema_version: 1; project_id: string; preset: PlatePreset; algorithm: "conservative-bbox-v1";
  spacing_mm: number; clearance_mm: number; tolerance_mm: number; instances: PlateInstance[]; validation: PlateVerdict; captured_at: string;
};
export type PlateRecipe = { id: string; project_id: string; name: string; current_version: number; created_at: string; updated_at: string; archived_at: string | null };
export type PlateVersion = { id: string; version: number; sha256: string; created_at: string };
export type SourceStatus = { instance_id?: string; revision_id?: string; state: string; detached: boolean };
export type PlateDetail = PlateRecipe & {
  version: PlateVersion & { content: PlateContent }; source_status: SourceStatus[]; target_warnings: string[]; requires_regeneration_check: true;
};
export type PlateInput = {
  base_version_id: string | null; preset: { id: string; version: number } | null; spacing_mm: number; clearance_mm: number;
  instances: { id: string; revision_id: string; sha256: string; units: Units; units_confirmed: true; transform: PlateTransform | null }[];
};
export type PlatePlan = { content: PlateContent; source_status: SourceStatus[]; target_warnings: string[]; can_generate: boolean };
export type PlateSaved = { id: string; version_id: string; version: number; sha256: string; validation: PlateVerdict; source_status: SourceStatus[]; target_warnings: string[] };

// Display/interaction math only. The server independently checks full source bytes,
// polygon/exclusion intersections, spacing and height before recording a verdict.
export function dimensions(source: PlateSource, units: Units): Vector3 {
  const factor = units === "inch" ? 25.4 : 1;
  return source.bounds.max.map((v, i) => (v - source.bounds.min[i]) * factor) as Vector3;
}
export function rotatedBounds(source: PlateSource, units: Units, degrees: number): Bounds {
  const scale = units === "inch" ? 25.4 : 1;
  const angle = degrees * Math.PI / 180;
  const trig = (v: number) => Math.abs(v) < 1e-12 ? 0 : v;
  const cosine = trig(Math.cos(angle)), sine = trig(Math.sin(angle));
  const corners = [source.bounds.min[0], source.bounds.max[0]].flatMap(x => [source.bounds.min[1], source.bounds.max[1]].map(y => [
    scale * (cosine * x - sine * y), scale * (sine * x + cosine * y),
  ]));
  return { min: [Math.min(...corners.map(p => p[0])), Math.min(...corners.map(p => p[1])), scale * source.bounds.min[2]],
    max: [Math.max(...corners.map(p => p[0])), Math.max(...corners.map(p => p[1])), scale * source.bounds.max[2]] };
}
export function instanceBounds(instance: PlateInstance): Bounds | null {
  if (!instance.transform) return null;
  const bounds = rotatedBounds(instance.source, instance.units, instance.transform.rotation_z_degrees);
  return { min: bounds.min.map((v, i) => v + instance.transform!.translation_mm[i]) as Vector3,
    max: bounds.max.map((v, i) => v + instance.transform!.translation_mm[i]) as Vector3 };
}
export function placeInstance(instance: PlateInstance, x: number, y: number, degrees = instance.transform?.rotation_z_degrees ?? 0): PlateInstance {
  if (![x, y, degrees].every(Number.isFinite) || Math.abs(x) > 1_000_000 || Math.abs(y) > 1_000_000 || Math.abs(degrees) > 360) throw new Error("Enter finite positions and a rotation between −360° and 360°.");
  const bounds = rotatedBounds(instance.source, instance.units, degrees);
  return { ...instance, transform: { rotation_z_degrees: degrees, translation_mm: [x - bounds.min[0], y - bounds.min[1], -bounds.min[2]] } };
}
export function plateInput(base: string | null, preset: PlateInput["preset"], spacing: number, clearance: number, instances: PlateInstance[]): PlateInput {
  if (!instances.length || instances.length > 100) throw new Error("Select between 1 and 100 instances.");
  if (![spacing, clearance].every(v => Number.isFinite(v) && v >= 0 && v <= 100)) throw new Error("Spacing and clearance must be between 0 and 100 mm.");
  const sources = new Map(instances.map(i => [i.source.revision_id, i.source]));
  if (sources.size > 32 || [...sources.values()].reduce((total, s) => total + s.bytes, 0) > 256*1024*1024 || [...sources.values()].reduce((total, s) => total + s.triangles, 0) > 4_000_000) throw new Error("Select at most 32 unique sources, 256 MiB and four million triangles for this plate.");
  return { base_version_id: base, preset, spacing_mm: spacing, clearance_mm: clearance, instances: instances.map(i => ({
    id: i.id, revision_id: i.source.revision_id, sha256: i.source.sha256, units: i.units, units_confirmed: i.units_confirmed, transform: i.transform,
  })) };
}
export function newInstances(source: PlateSource, units: Units, quantity: number): PlateInstance[] {
  if (!Number.isInteger(quantity) || quantity < 1 || quantity > 100) throw new Error("Quantity must be between 1 and 100.");
  return Array.from({ length: quantity }, () => ({ id: newInstanceId(), source, units, unit_scale: units === "inch" ? 25.4 : 1, units_confirmed: true, transform: null }));
}
export function newInstanceId(): string { return Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, "0")).join(""); }
const descriptions: Record<string, string> = {
  not_placed: "Not placed by this arrangement", outside_bed: "Outside the bed", bed_clearance: "Too close to the bed edge",
  exclusion_region: "Overlaps an excluded region", object_spacing: "Insufficient object spacing", above_max_height: "Exceeds printer height",
  below_bed: "Below the bed", not_on_bed: "Not resting on the bed", requires_byte_check: "Exact bytes will be rechecked",
  verified: "Exact bytes verified for this operation", source_deleted: "Original source was deleted", source_trashed: "Source is in Trash",
  source_missing: "Source is missing", source_unavailable: "Source is unavailable", source_changed: "Source changed",
  source_failed: "Source verification failed", source_pending: "Source verification is pending",
  preset_deleted: "Preset deleted; choose a new target before generating", preset_archived: "Using an archived preset snapshot",
  machine_deleted: "Machine deleted; choose a new target before generating", machine_archived: "Using an archived Machine snapshot",
};
export function plateReason(code: string): string { return descriptions[code] || "Source or layout requires review"; }
export function bedExtent(geometry: PresetGeometry): { width: number; depth: number } {
  const bed = geometry.bed_polygon_mm || [];
  return { width: Math.max(1, ...bed.map(p => p.x)), depth: Math.max(1, ...bed.map(p => p.y)) };
}
