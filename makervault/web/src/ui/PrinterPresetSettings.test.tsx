import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CapabilityProvider } from "../lib/CapabilityContext";
import type { Machine } from "../lib/api";
import PrinterPresetSettings from "./PrinterPresetSettings";

const machine: Machine = { id: "fixture", name: "Fixture printer", category: "fdm_printer", created_at: "2026-10-28", updated_at: "2026-10-28" };
describe("printer preset settings entry", () => {
  it("shows saved presets but no import authority to viewers", () => {
    const html = renderToStaticMarkup(<CapabilityProvider role="viewer"><PrinterPresetSettings machine={machine} onBack={() => {}} /></CapabilityProvider>);
    expect(html).toContain("Saved presets"); expect(html).toContain("offline"); expect(html).not.toContain("Start preset import");
  });
  it("offers all three adapters to members without automatic protocol launch", () => {
    const html = renderToStaticMarkup(<CapabilityProvider role="member"><PrinterPresetSettings machine={machine} onBack={() => {}} /></CapabilityProvider>);
    for (const name of ["Bambu Studio", "OrcaSlicer", "PrusaSlicer", "Start preset import"]) expect(html).toContain(name);
    expect(html).not.toContain("makersvault-open:"); expect(html).toContain("not printer discovery or control");
  });
  it("keeps archived Machine snapshots inspectable without new import", () => {
    const html = renderToStaticMarkup(<CapabilityProvider role="administrator"><PrinterPresetSettings machine={{ ...machine, archived_at: "2026-10-28" }} onBack={() => {}} /></CapabilityProvider>);
    expect(html).toContain("Saved presets"); expect(html).not.toContain("Start preset import");
  });
});
