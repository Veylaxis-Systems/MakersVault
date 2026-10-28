import { describe, expect, it } from "vitest";
import { capabilitiesForRole } from "./capabilities";
import { checkedPresetLaunch, parsePresetOverrides, presetDimensions, type PresetImport } from "./printerPresets";

const id = "a110b286-106e-48e5-9f42-eef370d09062";
function request(): PresetImport {
  const origin = "https://vault.example";
  return { id, state: "pending", adapter_id: "orca", origin, expires_at: 123, matching_code: null, preview: null, preview_digest: null, receipt: null,
    launch_url: "makersvault-open://import-presets?" + new URLSearchParams({ v: "1", endpoint: `${origin}/api/preset-imports/${id}`, adapter: "orca", capability: "a".repeat(64) }) };
}
describe("scoped printer preset review", () => {
  it("requires a current-vault exact operation, not arbitrary protocol destinations", () => {
    const r = request(); expect(checkedPresetLaunch(r, r.origin)).toBe(r.launch_url);
    expect(() => checkedPresetLaunch(r, "https://other.example")).toThrow();
    for (const change of ["&adapter=prusa", "&path=/private", "#", "&endpoint=https://other.example"]) expect(() => checkedPresetLaunch({ ...r, launch_url: r.launch_url + change }, r.origin)).toThrow();
    expect(() => checkedPresetLaunch({ ...r, launch_url: r.launch_url!.replace("import-presets?", "open?") }, r.origin)).toThrow();
    expect(() => checkedPresetLaunch({ ...r, adapter_id: "prusa" }, r.origin)).toThrow();
  });
  it("accepts only bounded typed layout overrides", () => {
    expect(parsePresetOverrides('{"max_height_mm":250,"nozzle_diameter_mm":0.6}')).toEqual({ max_height_mm: 250, nozzle_diameter_mm: .6 });
    expect(parsePresetOverrides("{}")).toEqual({});
    for (const bad of ['{"scripts":"private"}', '[]', 'null', '{"max_height_mm":1e999}', '{"bed_polygon_mm":[]}', '{"source_origin_mm":{"x":0,"y":0,"path":"private"}}', '{"nozzle_diameter_mm":0}', '{"exclusion_polygons_mm":[[]]}']) expect(() => parsePresetOverrides(bad)).toThrow();
  });
  it("labels bed dimensions without claiming a rectangle or print safety", () => {
    expect(presetDimensions({ bed_polygon_mm: [{ x: 0, y: 0 }, { x: 100, y: 0 }, { x: 0, y: 80 }], exclusion_polygons_mm: [], source_origin_mm: { x: -50, y: -40 }, max_height_mm: 120, nozzle_diameter_mm: .4 })).toBe("100 × 80 × 120 mm · 0.4 mm nozzle");
  });
  it("does not equate file-opening permission with preset import", () => {
    expect(capabilitiesForRole("viewer").createHandoff).toBe(true);
    expect(capabilitiesForRole("viewer").importPresets).toBe(false);
    expect(capabilitiesForRole("member").importPresets).toBe(true);
    expect(capabilitiesForRole("administrator").importPresets).toBe(true);
  });
});
