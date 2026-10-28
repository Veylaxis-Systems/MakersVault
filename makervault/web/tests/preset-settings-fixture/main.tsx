// Separate test-only entry. Never imported by the application entry or router.
import React from "react";
import { createRoot } from "react-dom/client";
import { CapabilityProvider } from "../../src/lib/CapabilityContext";
import { setSessionCsrfToken } from "../../src/lib/auth";
import type { VaultRole } from "../../src/lib/capabilities";
import PrinterPresetSettings from "../../src/ui/PrinterPresetSettings";
import "../../src/index.css";

const params = new URLSearchParams(window.location.search);
const role = params.get("role") as VaultRole || "member";
setSessionCsrfToken("synthetic-browser-fixture-csrf");
createRoot(document.getElementById("root")!).render(<main className="mx-auto max-w-5xl p-4"><CapabilityProvider role={role}>
  <PrinterPresetSettings machine={{ id: "fixture-machine", name: "Fixture printer", category: "fdm_printer", created_at: "2026-10-28", updated_at: "2026-10-28", archived_at: params.has("archived") ? "2026-10-28" : null }} onBack={() => {}} />
</CapabilityProvider></main>);
