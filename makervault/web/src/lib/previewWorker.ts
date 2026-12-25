import { parse3mf } from "./preview3mf";
import { parseStep } from "./previewStep";
import { PreviewParseError, type ParsedGeometry, type PreviewLimits as Limits } from "./previewTypes";
import { rasterizeMesh } from "./meshThumbnail";
import { renderKiCad } from "./previewKiCad";
import { drillExtensions, gerberLayers, summaryExtensions } from "./kiCadFormats";

type RequestMessage = {
  id: string;
  buffer: ArrayBuffer;
  ext: string;
  width: number;
  height: number;
  limits: Limits;
  mode: "thumbnail" | "geometry" | "drawing";
};

function ensureMemory(positions: number, indices: number, limits: Limits) {
  const estimated = positions * 4 + indices * 4;
  if (estimated > limits.maxMemoryBytes) {
    throw new PreviewParseError("memory_budget", "Preview geometry exceeds the memory budget");
  }
}

function validateGeometry(geometry: ParsedGeometry) {
  if (!geometry.triangleCount || !geometry.positions.length || !geometry.indices.length) {
    throw new PreviewParseError("invalid_geometry", "Preview contains no readable triangles");
  }
  for (let index = 0; index < geometry.positions.length; index += 1) {
    if (!Number.isFinite(geometry.positions[index])) {
      throw new PreviewParseError("invalid_geometry", "Preview contains invalid coordinates");
    }
  }
  return geometry;
}

function parseStl(buffer: ArrayBuffer, limits: Limits): ParsedGeometry {
  const bytes = new Uint8Array(buffer);
  if (bytes.byteLength < 15) {
    throw new PreviewParseError("malformed_stl", "STL is truncated");
  }
  const view = new DataView(buffer);
  if (bytes.byteLength >= 84) {
    const declared = view.getUint32(80, true);
    const expected = 84 + declared * 50;
    if (declared > 0 && expected <= bytes.byteLength) {
      if (declared > limits.maxTriangles) {
        throw new PreviewParseError("too_many_triangles", "STL exceeds the triangle budget");
      }
      ensureMemory(declared * 9, declared * 3, limits);
      const positions = new Float32Array(declared * 9);
      const indices = new Uint32Array(declared * 3);
      for (let triangle = 0; triangle < declared; triangle += 1) {
        const base = 84 + triangle * 50 + 12;
        for (let vertex = 0; vertex < 3; vertex += 1) {
          const source = base + vertex * 12;
          const target = triangle * 9 + vertex * 3;
          positions[target] = view.getFloat32(source, true);
          positions[target + 1] = view.getFloat32(source + 4, true);
          positions[target + 2] = view.getFloat32(source + 8, true);
          indices[triangle * 3 + vertex] = triangle * 3 + vertex;
        }
      }
      return validateGeometry({ positions, indices, triangleCount: declared });
    }
  }

  const text = new TextDecoder().decode(bytes);
  const values: number[] = [];
  const vertexPattern = /\bvertex\s+([-+\deE.]+)\s+([-+\deE.]+)\s+([-+\deE.]+)/gi;
  let match: RegExpExecArray | null;
  while ((match = vertexPattern.exec(text))) {
    values.push(Number(match[1]), Number(match[2]), Number(match[3]));
    if (values.length / 9 > limits.maxTriangles) {
      throw new PreviewParseError("too_many_triangles", "STL exceeds the triangle budget");
    }
  }
  const triangleCount = Math.floor(values.length / 9);
  if (values.length % 9 !== 0) {
    throw new PreviewParseError("malformed_stl", "STL facets are incomplete");
  }
  if (!triangleCount) {
    throw new PreviewParseError("malformed_stl", "STL contains no readable facets");
  }
  ensureMemory(values.length, triangleCount * 3, limits);
  const positions = Float32Array.from(values);
  const indices = Uint32Array.from({ length: triangleCount * 3 }, (_, index) => index);
  return validateGeometry({ positions, indices, triangleCount });
}

function parseObj(buffer: ArrayBuffer, limits: Limits): ParsedGeometry {
  const text = new TextDecoder().decode(buffer);
  const vertices: number[] = [];
  const indices: number[] = [];
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (line.startsWith("v ")) {
      const parts = line.slice(2).trim().split(/\s+/).slice(0, 3).map(Number);
      if (parts.length !== 3 || parts.some(value => !Number.isFinite(value))) {
        throw new PreviewParseError("malformed_obj", "OBJ contains an invalid vertex");
      }
      vertices.push(parts[0], parts[1], parts[2]);
    } else if (line.startsWith("f ")) {
      const face = line.slice(2).trim().split(/\s+/).map(token => Number(token.split("/")[0]));
      if (face.length < 3 || face.some(value => !Number.isInteger(value) || value === 0)) {
        throw new PreviewParseError("malformed_obj", "OBJ contains an invalid face");
      }
      const normalize = (value: number) => value > 0 ? value - 1 : vertices.length / 3 + value;
      const root = normalize(face[0]);
      for (let index = 1; index < face.length - 1; index += 1) {
        indices.push(root, normalize(face[index]), normalize(face[index + 1]));
        if (indices.length / 3 > limits.maxTriangles) {
          throw new PreviewParseError("too_many_triangles", "OBJ exceeds the face budget");
        }
      }
    }
  }
  if (indices.some(index => index < 0 || index * 3 + 2 >= vertices.length)) {
    throw new PreviewParseError("malformed_obj", "OBJ face references a missing vertex");
  }
  if (!indices.length) {
    throw new PreviewParseError("malformed_obj", "OBJ contains no readable faces");
  }
  ensureMemory(vertices.length, indices.length, limits);
  return validateGeometry({
    positions: Float32Array.from(vertices),
    indices: Uint32Array.from(indices),
    triangleCount: indices.length / 3,
  });
}

async function parseGeometry(message: RequestMessage): Promise<ParsedGeometry> {
  if (message.buffer.byteLength > message.limits.maxBytes) {
    throw new PreviewParseError("file_too_large", "Model exceeds the preview file-size budget");
  }
  switch (message.ext.toLowerCase()) {
    case "stl": return parseStl(message.buffer, message.limits);
    case "obj": return parseObj(message.buffer, message.limits);
    case "3mf": return parse3mf(message.buffer, message.limits);
    case "step":
    case "stp": return parseStep(message.buffer, message.limits);
    default: throw new PreviewParseError("browser_unsupported", "This format has no isolated preview parser");
  }
}

function buildVertexNormals(geometry: ParsedGeometry, limits: Limits) {
  ensureMemory(geometry.positions.length * 2, geometry.indices.length, limits);
  const normals = new Float32Array(geometry.positions.length);
  const { positions, indices } = geometry;
  for (let triangle = 0; triangle < geometry.triangleCount; triangle += 1) {
    const ia = indices[triangle * 3] * 3;
    const ib = indices[triangle * 3 + 1] * 3;
    const ic = indices[triangle * 3 + 2] * 3;
    const abx = positions[ib] - positions[ia];
    const aby = positions[ib + 1] - positions[ia + 1];
    const abz = positions[ib + 2] - positions[ia + 2];
    const acx = positions[ic] - positions[ia];
    const acy = positions[ic + 1] - positions[ia + 1];
    const acz = positions[ic + 2] - positions[ia + 2];
    const nx = aby * acz - abz * acy;
    const ny = abz * acx - abx * acz;
    const nz = abx * acy - aby * acx;
    for (const offset of [ia, ib, ic]) {
      normals[offset] += nx;
      normals[offset + 1] += ny;
      normals[offset + 2] += nz;
    }
  }
  for (let index = 0; index < normals.length; index += 3) {
    const length = Math.hypot(normals[index], normals[index + 1], normals[index + 2]) || 1;
    normals[index] /= length;
    normals[index + 1] /= length;
    normals[index + 2] /= length;
  }
  return normals;
}

function renderThumbnail(geometry: ParsedGeometry, message: RequestMessage) {
  // Keep the same aspect ratio across card sizes and cap persisted images at 512px.
  const scale = Math.min(2, 512 / Math.max(message.width, message.height));
  const width = Math.max(1, Math.round(message.width * scale));
  const height = Math.max(1, Math.round(message.height * scale));
  const pixels = rasterizeMesh(geometry, width, height, message.limits);
  return new ImageData(pixels, width, height);
}

self.onmessage = async (event: MessageEvent<RequestMessage>) => {
  const message = event.data;
  try {
    if (message.mode === "drawing") {
      // Keep the image alive after worker termination, including on WebKit.
      const { buffer, limits, width, height, ext } = message;
      const fabrication = drillExtensions.has(ext) || Object.prototype.hasOwnProperty.call(gerberLayers, ext);
      const pixels = (fabrication || summaryExtensions.has(ext)
        ? (await import("./previewFabrication")).renderFabrication(buffer, limits, width, height, ext)
        : renderKiCad(buffer, limits, width, height, ext === "kicad-back")).data;
      self.postMessage({ id: message.id, ok: true, pixels }, { transfer: [pixels.buffer] });
      return;
    }
    const geometry = await parseGeometry(message);
    if (message.mode === "geometry") {
      const normals = buildVertexNormals(geometry, message.limits);
      self.postMessage(
        { id: message.id, ok: true, geometry: { ...geometry, normals } },
        { transfer: [geometry.positions.buffer, geometry.indices.buffer, normals.buffer] },
      );
      return;
    }
    const image = renderThumbnail(geometry, message);
    self.postMessage({ id: message.id, ok: true, image }, { transfer: [image.data.buffer] });
  } catch (error) {
    const reason = error instanceof PreviewParseError ? error.reason : "invalid_geometry";
    const detail = error instanceof Error ? error.message : "Preview generation failed";
    self.postMessage({ id: message.id, ok: false, reason, detail });
  }
};
