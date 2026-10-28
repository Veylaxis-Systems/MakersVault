import { describe, expect, it } from "vitest";
import { plateAdapters, plateHandoffUrl, type PlateAdapter, type PlateGrant } from "./plateHandoff";

const identity = "a".repeat(64);
const grant: PlateGrant = { redeem_url: "/plates/handoff/redeem", grant: "fixtureheader.fixturepayload.fixturesignature", filename: `plate-${identity}.3mf`,
  expires_in: 90, adapter_id: "bambu", content_role: "generated_plate", sha256: "b".repeat(64), size: 1234, artifact_id: identity };

describe("exact generated plate protocol", () => {
  it.each(Object.keys(plateAdapters) as PlateAdapter[])("binds only the selected %s and API route with no write authority", adapter => {
    const url = new URL(plateHandoffUrl({ ...grant, adapter_id: adapter }, adapter, "https://vault.example/api/"));
    expect(url.protocol).toBe("makersvault-open:");
    const fields: Record<string, string> = {};
    url.searchParams.forEach((value, key) => { fields[key] = value; });
    expect(fields).toEqual({ redeem: "https://vault.example/api/plates/handoff/redeem", grant: grant.grant,
      filename: grant.filename, adapter, role: "generated_plate", sha256: grant.sha256, size: "1234", artifact: identity });
  });
  it.each([
    { redeem_url: "https://other.example/plates/handoff/redeem" }, { redeem_url: "/handoff/redeem" }, { adapter_id: "orca" },
    { content_role: "prepared" }, { sha256: "x" }, { size: 0 }, { size: 268435457 }, { size: 1.2 },
    { filename: `../plate-${identity}.3mf` }, { artifact_id: "b".repeat(64) }, { expires_in: 91 }, { grant: "opaque" },
  ])("refuses mismatched grant metadata: %j", patch => {
    expect(() => plateHandoffUrl({ ...grant, ...patch } as PlateGrant, "bambu", "https://vault.example/api")).toThrow();
  });
  it.each(["file:///tmp", "https://user:secret@vault.example", "https://vault.example?query", "https://vault.example#fragment"])("refuses unsafe API base %s", base => {
    expect(() => plateHandoffUrl(grant, "bambu", base)).toThrow();
  });
});
