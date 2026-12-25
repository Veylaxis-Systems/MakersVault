import { PreviewParseError, type ParsedGeometry, type PreviewLimits } from "./previewTypes";

// Orthographic view along (3, 2, 3), matching the initial detail camera.
// Resolve four depth samples per pixel instead of outlining individual facets.
export function rasterizeMesh(
  geometry: ParsedGeometry,
  width: number,
  height: number,
  limits: PreviewLimits,
): Uint8ClampedArray {
  const { positions, indices } = geometry;
  const w = 2 * width,
    h = 2 * height;
  // Include projected coordinates, depth, lighting, output and PNG canvas copies.
  const bytes = positions.byteLength + indices.byteLength + positions.length * 8 + w * h * 5 + width * height * 16;
  if (bytes > limits.maxMemoryBytes || width > 512 || height > 512) {
    throw new PreviewParseError("memory_budget", "Thumbnail exceeds the preview memory budget");
  }

  const points = new Float64Array(positions.length);
  let left = Infinity,
    right = -Infinity,
    top = Infinity,
    bottom = -Infinity,
    front = -Infinity;
  for (let i = 0; i < positions.length; i += 3) {
    const x = positions[i],
      y = positions[i + 1],
      z = positions[i + 2];
    const u = (x - z) / Math.SQRT2;
    const v = (x + z - 3 * y) / Math.sqrt(11);
    const depth = (3 * x + 2 * y + 3 * z) / Math.sqrt(22);
    points[i] = u;
    points[i + 1] = v;
    points[i + 2] = depth;
    left = Math.min(left, u);
    right = Math.max(right, u);
    top = Math.min(top, v);
    bottom = Math.max(bottom, v);
    front = Math.max(front, depth);
  }
  const scale = 0.89 * Math.min(w / (right - left), h / (bottom - top));
  if (!Number.isFinite(scale)) throw new PreviewParseError("invalid_geometry", "No visible surface");
  const midX = (right + left) / 2,
    midY = (top + bottom) / 2;
  for (let i = 0; i < points.length; i += 3) {
    // Snap shared edges to a common subpixel grid. Samples are at integer coordinates.
    points[i] = Math.round(((points[i] - midX) * scale + (w - 1) / 2) * 256) / 256;
    points[i + 1] = Math.round(((points[i + 1] - midY) * scale + (h - 1) / 2) * 256) / 256;
    points[i + 2] = (points[i + 2] - front) * scale;
  }

  const depth = new Float32Array(w * h).fill(-Infinity);
  const light = new Uint8Array(w * h);
  for (let i = 0; i < indices.length; i += 3) {
    const a = indices[i] * 3,
      b = indices[i + 1] * 3,
      c = indices[i + 2] * 3;
    const ax = points[a],
      ay = points[a + 1],
      az = points[a + 2];
    const bx = points[b],
      by = points[b + 1],
      cx = points[c],
      cy = points[c + 1];
    const ux = bx - ax,
      uy = by - ay,
      vx = cx - ax,
      vy = cy - ay;
    const area = ux * vy - uy * vx;
    if (!area) continue;
    const x0 = Math.max(0, Math.ceil(Math.min(ax, bx, cx)));
    const x1 = Math.min(w - 1, Math.floor(Math.max(ax, bx, cx)));
    const y0 = Math.max(0, Math.ceil(Math.min(ay, by, cy)));
    const y1 = Math.min(h - 1, Math.floor(Math.max(ay, by, cy)));
    if (x0 > x1 || y0 > y1) continue;

    // Shade the visible side even when a mesh has inconsistent winding.
    const px = positions[b] - positions[a],
      py = positions[b + 1] - positions[a + 1],
      pz = positions[b + 2] - positions[a + 2];
    const qx = positions[c] - positions[a],
      qy = positions[c + 1] - positions[a + 1],
      qz = positions[c + 2] - positions[a + 2];
    const nx = py * qz - pz * qy,
      ny = pz * qx - px * qz,
      nz = px * qy - py * qx;
    const length = Math.hypot(nx, ny, nz);
    if (!length) continue;
    // The image's Y axis points down, reversing the projected winding.
    const sign = Math.sign(area);
    const key = (-sign * (0.16 * nx + 0.84 * ny + 0.52 * nz)) / length;
    const fill = (-sign * (0.91 * nx - 0.12 * ny - 0.4 * nz)) / length;
    const shade = Math.round(105 + key * 42 + Math.max(0, key) * 62 + Math.max(0, fill) * 34);
    // Edge functions give the barycentric weights multiplied by signed area.
    // Increment them along each scanline and interpolate camera-space depth.
    const dzB = (points[b + 2] - az) / area,
      dzC = (points[c + 2] - az) / area;
    for (let y = y0; y <= y1; y++) {
      let wb = (x0 - ax) * vy - (y - ay) * vx;
      let wc = (y - ay) * ux - (x0 - ax) * uy;
      for (let x = x0, j = y * w + x0; x <= x1; x++, j++, wb += vy, wc -= uy) {
        if (wb * sign < 0 || wc * sign < 0 || (area - wb - wc) * sign < 0) continue;
        const z = az + wb * dzB + wc * dzC;
        if (z > depth[j]) {
          depth[j] = z;
          light[j] = shade;
        }
      }
    }
  }

  const pixels = new Uint8ClampedArray(width * height * 4);
  let visible = false;
  for (let y = 0, i = 0; y < h; y += 2) {
    for (let x = 0; x < w; x += 2, i += 4) {
      const j = y * w + x;
      const a = light[j],
        b = light[j + 1],
        c = light[j + w],
        d = light[j + w + 1];
      const count = +(a > 0) + +(b > 0) + +(c > 0) + +(d > 0);
      if (!count) continue;
      visible = true;
      const shade = (a + b + c + d) / count;
      pixels[i] = shade - 24;
      pixels[i + 1] = shade;
      pixels[i + 2] = shade + 24;
      pixels[i + 3] = (count * 255) / 4;
    }
  }
  if (!visible) throw new PreviewParseError("invalid_geometry", "No visible surface");
  return pixels;
}
