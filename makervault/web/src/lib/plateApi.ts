import { getApiBase, UnauthorizedError, type Asset, type ArtifactRevision } from "./api";
import { authHeaders, sessionFetch } from "./auth";
import type { PrinterPreset } from "./printerPresets";
import type { PlateDetail, PlateInput, PlatePlan, PlateRecipe, PlateSaved, PlateSource, PlateVersion } from "./plates";
import { plateHandoffUrl, type PlateAdapter, type PlateGrant } from "./plateHandoff";

async function request<T>(path: string, body?: unknown, signal?: AbortSignal, base = getApiBase()): Promise<T> {
  const response = await sessionFetch(`${base}${path}`, { method: body === undefined ? "GET" : "POST",
    headers: authHeaders(body === undefined ? {} : { "Content-Type": "application/json" }),
    body: body === undefined ? undefined : JSON.stringify(body), signal, cache: "no-store" });
  if (response.status === 401) throw new UnauthorizedError();
  if (!response.ok) {
    let message = "Plate operation failed. Review your selection and retry.";
    try { const data = await response.json(); if (typeof data?.detail === "string") message = data.detail; } catch { /* No raw error pages. */ }
    throw new Error(message);
  }
  return response.json();
}
const id = encodeURIComponent;
export const listPlates = (projectId: string, archived: boolean, offset = 0, signal?: AbortSignal) => request<{ items: PlateRecipe[] }>(`/project/${id(projectId)}/plates?include_archived=${archived}&offset=${offset}&limit=100`, undefined, signal);
export const getPlate = (recipeId: string, version?: number, signal?: AbortSignal) => request<PlateDetail>(`/plate-recipes/${id(recipeId)}${version === undefined ? "" : `/versions/${version}`}`, undefined, signal);
export const plateVersions = (recipeId: string, offset = 0, signal?: AbortSignal) => request<{ items: PlateVersion[] }>(`/plate-recipes/${id(recipeId)}/versions?offset=${offset}&limit=100`, undefined, signal);
export const analyzePlateSource = (projectId: string, revisionId: string, signal?: AbortSignal) => request<{ sources: PlateSource[]; units: "undeclared"; requires_dimension_confirmation: true }>(`/project/${id(projectId)}/plate-analysis`, { revision_ids: [revisionId] }, signal);
export const planPlate = (projectId: string, recipeId: string | null, body: PlateInput, operation: "arrange" | "validate", signal?: AbortSignal) => request<PlatePlan>(`/project/${id(projectId)}/plate-layout`, { ...body, recipe_id: recipeId, operation }, signal);
export const savePlate = (projectId: string, recipeId: string | null, body: PlateInput, name: string, expectedVersion: number | null, signal?: AbortSignal) => request<PlateSaved>(recipeId ? `/plate-recipes/${id(recipeId)}/versions` : `/project/${id(projectId)}/plates`, { ...body, name, expected_version: expectedVersion }, signal);
export const archivePlate = (recipeId: string, archived: boolean, signal?: AbortSignal) => request<PlateRecipe>(`/plate-recipes/${id(recipeId)}/${archived ? "archive" : "restore"}`, {}, signal);
export const deletePlate = (recipeId: string, confirmation: string, signal?: AbortSignal) => request<{ deleted: boolean }>(`/plate-recipes/${id(recipeId)}/permanent`, { confirmation }, signal);
export const platePresets = (offset = 0, signal?: AbortSignal) => request<{ items: PrinterPreset[]; has_more: boolean }>(`/printer-presets?offset=${offset}&limit=100`, undefined, signal);
export const plateCandidates = (projectId: string, query: string, offset = 0, signal?: AbortSignal) => request<Asset[]>(`/assets?${new URLSearchParams({ project_id: projectId, q: query, offset: String(offset), limit: "40" })}`, undefined, signal);
export const plateRevisions = (assetId: string, signal?: AbortSignal) => request<ArtifactRevision[]>(`/asset/${id(assetId)}/revisions`, undefined, signal);

export async function preparePlateHandoff(recipe: PlateDetail, adapter: PlateAdapter, signal?: AbortSignal): Promise<{ url: string; expiresAt: number }> {
  // Start the local lifetime before generation/network transit, not on receipt.
  const started = Date.now();
  const base = getApiBase();
  const result = await request<PlateGrant>(`/plate-recipes/${id(recipe.id)}/handoff`, {
    version_id: recipe.version.id, sha256: recipe.version.sha256, adapter_id: adapter,
  }, signal, base);
  const url = plateHandoffUrl(result, adapter, new URL(base, window.location.href).href);
  const expiresAt = started + result.expires_in * 1000;
  if (Date.now() >= expiresAt) throw new Error("Plate handoff expired. Request a fresh link.");
  return { url, expiresAt };
}

export async function downloadPlate(recipe: PlateDetail, signal?: AbortSignal): Promise<{ blob: Blob; filename: string }> {
  const response = await sessionFetch(`${getApiBase()}/plate-recipes/${id(recipe.id)}/export`, {
    method: "POST", headers: authHeaders({ "Content-Type": "application/json" }), cache: "no-store", signal,
    body: JSON.stringify({ version_id: recipe.version.id, sha256: recipe.version.sha256 }),
  });
  if (response.status === 401) throw new UnauthorizedError();
  if (!response.ok) {
    let message = "Unable to export this saved plate. Review its layout and source availability.";
    try { const value = await response.json(); if (typeof value?.detail === "string") message = value.detail; } catch { /* No raw server page. */ }
    throw new Error(message);
  }
  return readPlateDownload(response, signal);
}

export async function readPlateDownload(response: Response, signal?: AbortSignal): Promise<{ blob: Blob; filename: string }> {
  const identity = response.headers.get("X-MakersVault-Plate-Identity") || "";
  const length = response.headers.get("Content-Length") || "";
  if (!/^[a-f0-9]{64}$/.test(identity) || !/^[0-9]{1,10}$/.test(length) || Number(length) < 1 || Number(length) > 256*1024*1024
    || response.headers.get("Content-Type")?.split(";")[0] !== "model/3mf" || !response.body) {
    await response.body?.cancel();
    throw new Error("Invalid or oversized plate download.");
  }
  const reader = response.body.getReader(), chunks: ArrayBuffer[] = [];
  let size = 0, complete = false;
  const abort = () => { void reader.cancel().catch(() => undefined); };
  signal?.addEventListener("abort", abort, { once: true });
  try {
    while (true) {
      signal?.throwIfAborted();
      const { done, value } = await reader.read();
      signal?.throwIfAborted();
      if (done) break;
      size += value.byteLength;
      if (size > Number(length)) throw new Error("Plate download exceeded its declared size.");
      // Owned ArrayBuffers avoid keeping an oversized underlying chunk alive.
      chunks.push(new Uint8Array(value).buffer);
    }
    if (size !== Number(length)) throw new Error("Plate download was interrupted; retry.");
    complete = true;
    return { blob: new Blob(chunks, { type: "model/3mf" }), filename: `plate-${identity}.3mf` };
  } finally {
    signal?.removeEventListener("abort", abort);
    if (!complete) await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
