import { describe, expect, it } from "vitest";
import { dimensions, instanceBounds, newInstances, placeInstance, plateInput, plateReason, type PlateSource } from "./plates";

const source: PlateSource = { asset_id: "asset", revision_id: "revision", sha256: "a".repeat(64), bytes: 184, filename: "part.stl",
  triangles: 2, format: "binary", bounds: { min: [-10, 20, -3], max: [0, 40, 2] } };
describe("plate display math and strict request construction", () => {
  it("records explicit inch conversion without changing the source", () => {
    const before = JSON.stringify(source), instance = newInstances(source, "inch", 1)[0];
    expect(dimensions(source, "mm")).toEqual([10, 20, 5]);
    expect(dimensions(source, "inch")).toEqual([254, 508, 127]);
    expect(instance.unit_scale).toBe(25.4); expect(instance.transform).toBeNull();
    expect(JSON.stringify(source)).toBe(before);
  });
  it.each([0, 90, -90, 180, 360, 33])("grounds the original coordinate origin at rotation %s", degrees => {
    const original = newInstances(source, "mm", 1)[0], placed = placeInstance(original, 7, 11, degrees);
    const bounds = instanceBounds(placed)!;
    expect(bounds.min[0]).toBeCloseTo(7); expect(bounds.min[1]).toBeCloseTo(11); expect(bounds.min[2]).toBe(0); expect(bounds.max[2]).toBe(5);
    expect(original.transform).toBeNull(); expect(placed.transform!.rotation_z_degrees).toBe(degrees);
    if (degrees === 90) expect(bounds).toEqual({ min: [7, 11, 0], max: [27, 21, 5] });
  });
  it("never sends source geometry or preset snapshot authority", () => {
    const value = plateInput(null, { id: "preset", version: 3 }, 2, 1, newInstances(source, "mm", 1));
    expect(Object.keys(value.instances[0]).sort()).toEqual(["id", "revision_id", "sha256", "transform", "units", "units_confirmed"]);
    expect(JSON.stringify(value)).not.toContain("bounds"); expect(JSON.stringify(value)).not.toContain("asset_id");
  });
  it("counts shared source bytes once and enforces instance/unique-source budgets", () => {
    const large = { ...source, bytes: 100_000_084, triangles: 2_000_000 };
    const repeated = newInstances(large, "mm", 100);
    expect(new Set(repeated.map(i => i.id)).size).toBe(100);
    expect(plateInput(null, null, 2, 1, repeated).instances).toHaveLength(100);
    expect(() => plateInput(null, null, 2, 1, [...repeated, repeated[0]])).toThrow("100");
    expect(() => plateInput(null, null, 2, 1, repeated.slice(0, 3).map((i, n) => ({ ...i, source: { ...large, revision_id: `r${n}` } })))).toThrow("256 MiB");
  });
  it("rejects empty, nonfinite and hidden fractional quantities", () => {
    expect(() => newInstances(source, "mm", 1.5)).toThrow();
    expect(() => plateInput(null, null, 2, 1, [])).toThrow();
    const instance = newInstances(source, "mm", 1)[0];
    expect(() => placeInstance(instance, Infinity, 0)).toThrow();
    expect(() => placeInstance(instance, 0, 0, 361)).toThrow();
    expect(() => plateInput(null, null, NaN, 1, [instance])).toThrow();
    expect(plateReason("not_placed")).toBe("Not placed by this arrangement");
    expect(plateReason("private-source-line")).not.toContain("private-source-line");
  });
});
