import { defineConfig } from "vite";
import { occtCspPlugin } from "./build/occt-csp.mjs";

function normalizeHostEntry(entry) {
  // Accept full URLs or bare hostnames and strip protocol/port when present.
  try {
    const parsed = new URL(entry);
    return parsed.hostname;
  } catch {
    return entry.split(":")[0]; // handle host:port input
  }
}

// Vite already accepts localhost and IP addresses. API hosts and CORS origins
// do not grant permission to serve the development source tree.
const resolvedAllowedHosts = (process.env.VITE_ALLOWED_HOSTS || "")
  .split(",")
  .map((host) => normalizeHostEntry(host.trim()).toLowerCase())
  .filter((host) => host && !host.includes("*") && !["true", "1"].includes(host));

export default defineConfig({
  plugins: [occtCspPlugin()],
  worker: {format:"es",plugins:()=>[occtCspPlugin()]},
  server: {
    allowedHosts: resolvedAllowedHosts,
  },
  preview: {
    allowedHosts: resolvedAllowedHosts,
  },
});
