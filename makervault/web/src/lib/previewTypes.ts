export type PreviewLimits = {
  maxBytes: number; maxTriangles: number; maxExpandedBytes: number;
  maxEntries: number; maxMemoryBytes: number;
};
export type ParsedGeometry = { positions: Float32Array; indices: Uint32Array; triangleCount: number };
export class PreviewParseError extends Error {
  constructor(public reason: string, message: string) { super(message); }
}
