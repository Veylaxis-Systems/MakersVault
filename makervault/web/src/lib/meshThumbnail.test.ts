import { describe, expect, it } from "vitest";
import { rasterizeMesh } from "./meshThumbnail";
import type { ParsedGeometry, PreviewLimits } from "./previewTypes";

const limits: PreviewLimits = {
  maxBytes: 16 << 20,
  maxExpandedBytes: 64 << 20,
  maxEntries: 256,
  maxMemoryBytes: 128 << 20,
  maxTriangles: 100_000,
};

// Camera basis in integer coordinates. Moving along the view ray changes only depth.
function vertex(u: number, v: number, depth = 0) {
  return [u + v + 3 * depth, -3 * v + 2 * depth, -u + v + 3 * depth];
}
function mesh(vertices: number[][], faces: number[]): ParsedGeometry {
  return {
    positions: new Float32Array(vertices.flat()),
    indices: new Uint32Array(faces),
    triangleCount: faces.length / 3,
  };
}
const square = [vertex(-2, -1), vertex(2, -1), vertex(2, 1), vertex(-2, 1)];
const render = (model: ParsedGeometry) => rasterizeMesh(model, 120, 120, limits);
const pixel = (image: Uint8ClampedArray, x: number, y: number) =>
  Array.from(image.slice((y * 120 + x) * 4, (y * 120 + x) * 4 + 4));

describe("solid model thumbnails", () => {
  it("has no seams across shared edges, including reversed winding", () => {
    const pixels = render(mesh(square, [0, 1, 2, 0, 3, 2]));
    const center = pixel(pixels, 60, 60);
    expect(center[3]).toBe(255);
    expect(pixel(pixels, 0, 0)[3]).toBe(0);
    for (let i = 25; i < 95; i++) expect(pixel(pixels, i, i)).toEqual(center);
  });

  it("selects the closest surface per sample when two triangles intersect", () => {
    const points = [...square, vertex(-2, -1, -1), vertex(2, -1, 1), vertex(2, 1, 1), vertex(-2, 1, -1)];
    const flat = [0, 1, 2, 0, 2, 3],
      tilted = [4, 5, 6, 4, 6, 7];
    const a = render(mesh(points, flat)),
      b = render(mesh(points, tilted));
    const both = render(mesh(points, [...flat, ...tilted]));
    expect(pixel(a, 40, 60)).not.toEqual(pixel(b, 40, 60));
    expect(pixel(both, 40, 60)).toEqual(pixel(a, 40, 60));
    expect(pixel(both, 80, 60)).toEqual(pixel(b, 80, 60));
    expect(render(mesh(points, [...tilted, ...flat]))).toEqual(both);
  });

  it("keeps real openings transparent", () => {
    const rim = [...square, vertex(-1, -0.5), vertex(1, -0.5), vertex(1, 0.5), vertex(-1, 0.5)];
    const image = render(mesh(rim, [0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6, 3, 0, 4, 3, 4, 7]));
    expect(pixel(image, 60, 60)[3]).toBe(0);
    expect(pixel(image, 60, 20)[3]).toBe(255);
  });

  it("uses all faces at the default 100,000 triangle limit", () => {
    const stripCount = limits.maxTriangles / 2;
    const positions = new Float32Array(6 * (stripCount + 1)),
      indices = new Uint32Array(6 * stripCount);
    for (let i = 0; i <= stripCount; i++) {
      const x = (4 * i) / stripCount - 2;
      positions.set(vertex(x, -1), i * 6);
      positions.set(vertex(x, 1), i * 6 + 3);
      const a = i * 2;
      if (i < stripCount) indices.set([a, a + 1, a + 2, a + 2, a + 1, a + 3], i * 6);
    }
    const pixels = rasterizeMesh({ positions, indices, triangleCount: limits.maxTriangles }, 512, 300, limits);
    for (let x = 150; x < 362; x++) expect(pixels[(150 * 512 + x) * 4 + 3]).toBe(255);
  });

  it("checks memory before allocating the sample buffers and rejects invisible geometry", () => {
    const model = mesh(square, [0, 1, 2]);
    expect(() => rasterizeMesh(model, 512, 512, { ...limits, maxMemoryBytes: 1024 })).toThrow("memory budget");
    expect(() => render(mesh(square, [0, 0, 0]))).toThrow("No visible surface");
  });
});
