// Test-only entry, never imported by the application's entry/router.
import React from "react";
import { createRoot } from "react-dom/client";
import { CapabilityProvider } from "../../src/lib/CapabilityContext";
import { setSessionCsrfToken } from "../../src/lib/auth";
import type { VaultRole } from "../../src/lib/capabilities";
import ProjectPlates from "../../src/ui/ProjectPlates";
import "../../src/index.css";

const params = new URLSearchParams(location.search);
const role = (params.get("role") || "member") as VaultRole;
if (params.has("real")) {
  (window as unknown as { __MAKERSVAULT_CONFIG__: { apiUrl: string } }).__MAKERSVAULT_CONFIG__ = { apiUrl: location.origin + "/api" };
  // The actual login supplies HttpOnly session and readable CSRF cookies; use
  // the normal sessionFetch policy, not the synthetic fixture token.
} else setSessionCsrfToken("synthetic-browser-fixture-csrf");
createRoot(document.getElementById("root")!).render(<React.StrictMode><main className="mx-auto max-w-6xl p-4"><CapabilityProvider role={role}>
  <ProjectPlates projectId="fixture-project" />
</CapabilityProvider></main></React.StrictMode>);
