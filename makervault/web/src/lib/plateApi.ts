import { getApiBase, UnauthorizedError, type Asset, type ArtifactRevision } from "./api";
import { authHeaders, sessionFetch } from "./auth";
import type { PrinterPreset } from "./printerPresets";
import type { PlateDetail, PlateInput, PlatePlan, PlateRecipe, PlateSaved, PlateSource, PlateVersion } from "./plates";

async function request<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await sessionFetch(`${getApiBase()}${path}`, { method: body === undefined ? "GET" : "POST",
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
