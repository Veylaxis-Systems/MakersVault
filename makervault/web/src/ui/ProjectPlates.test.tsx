import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { CapabilityProvider } from "../lib/CapabilityContext";
import ProjectPlates from "./ProjectPlates";

it("keeps plate history visible without granting a viewer editing controls", () => {
  const html = renderToStaticMarkup(<CapabilityProvider role="viewer"><ProjectPlates projectId="fixture" /></CapabilityProvider>);
  expect(html).toContain("Plates"); expect(html).toContain("Reload plate list"); expect(html).not.toContain("Make Plate</button>");
});
it("offers members an explicit Make Plate action, never auto-launching a slicer", () => {
  const html = renderToStaticMarkup(<CapabilityProvider role="member"><ProjectPlates projectId="fixture" /></CapabilityProvider>);
  expect(html).toContain("Make Plate</button>"); expect(html).toContain("No slicing or printer control"); expect(html).not.toContain("makersvault-open:");
});
