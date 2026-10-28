// Kept separate from stored-asset grants: generated plates have no asset/file ID
// and confer neither preset-import nor settings-write authority.
export const plateAdapters = { bambu: "Bambu Studio", orca: "OrcaSlicer", prusa: "PrusaSlicer" } as const;
export type PlateAdapter = keyof typeof plateAdapters;
export type PlateGrant = {
  redeem_url: string; grant: string; filename: string; expires_in: number;
  adapter_id: PlateAdapter; content_role: "generated_plate"; sha256: string; size: number; artifact_id: string;
};

export function plateHandoffUrl(value: PlateGrant, adapter: PlateAdapter, apiBase: string): string {
  const base = new URL(apiBase);
  if (!["http:", "https:"].includes(base.protocol) || base.username || base.password || base.search || base.hash
    || !Object.prototype.hasOwnProperty.call(plateAdapters, adapter) || value.adapter_id !== adapter || value.content_role !== "generated_plate"
    || value.redeem_url !== "/plates/handoff/redeem" || value.expires_in !== 90
    || typeof value.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(value.sha256)
    || typeof value.artifact_id !== "string" || !/^[a-f0-9]{64}$/.test(value.artifact_id)
    || !Number.isSafeInteger(value.size) || value.size < 1 || value.size > 256*1024*1024
    || value.filename !== `plate-${value.artifact_id}.3mf` || typeof value.grant !== "string"
    || value.grant.length < 16 || value.grant.length > 4096 || !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value.grant)) {
    throw new Error("Invalid plate handoff. Request a fresh link.");
  }
  const redeem = `${base.href.replace(/\/$/, "")}/plates/handoff/redeem`;
  const query = new URLSearchParams({ redeem, grant: value.grant, filename: value.filename, adapter,
    role: value.content_role, sha256: value.sha256, size: String(value.size), artifact: value.artifact_id });
  return `makersvault-open://open?${query}`;
}
