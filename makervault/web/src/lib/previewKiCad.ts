import { PreviewParseError, type PreviewLimits } from "./previewTypes";

// Read just the S-expressions in a single drawing. No library resolution,
// filesystem references, scripting, HTML or user-provided SVG.
type Node = { kind: string; args: string[]; children: Node[] };
type Point = [number, number];
type Transform = (p: Point) => Point;
type Stroke = { points: Point[]; color: string; width: number; fill?: string };
type Label = {
  point: Point;
  text: string;
  color: string;
  height: number;
  angle: number;
  align: CanvasTextAlign;
};
const invalid = (): never => {
  throw new PreviewParseError("invalid_geometry", "Unreadable KiCad drawing");
};
const tooLarge = (): never => {
  throw new PreviewParseError("memory_budget", "KiCad preview exceeds its budget");
};
const field = (n: Node, name: string) => n.children.find((c) => c.kind === name);
const value = (n: Node, name: string) => field(n, name)?.args[0];
const number = (s?: string, fallback = 0) => {
  if (s === undefined) return fallback;
  const v = Number(s);
  return Number.isFinite(v) && Math.abs(v) <= 1e6 ? v : invalid();
};
const point = (n: Node): Point => [number(n.args[0]), number(n.args[1])];
const radians = (angle: number) => (angle * Math.PI) / 180;
const identity: Transform = (p) => p;

function placement(at: Node, schematic = false, mirror?: string): Transform {
  const [x, y] = point(at);
  const a = radians(-number(at.args[2]));
  const co = Math.cos(a),
    si = Math.sin(a);
  return ([u, v]) => {
    if (schematic) v *= -1;
    if (mirror === "x") v *= -1;
    if (mirror === "y") u *= -1;
    return [x + u * co - v * si, y + u * si + v * co];
  };
}

function parse(buffer: ArrayBuffer, budget: { bytes: number }) {
  budget.bytes -= buffer.byteLength * 3;
  if (budget.bytes < 0) tooLarge();
  const source = new TextDecoder("utf-8", { fatal: true }).decode(buffer);
  const token = /\s+|;[^\r\n]*|[()]|"(?:[^"\\]|\\.)*"|[^\s()"]+/y;
  const stack: Node[] = [];
  let root: Node | undefined;
  while (token.lastIndex < source.length) {
    const text = token.exec(source)?.[0] ?? invalid();
    if (/^[\s;]/.test(text)) continue;
    const parent = stack[stack.length - 1];
    if (text === "(") {
      if (stack.length > 80) invalid();
      budget.bytes -= 256;
      const node: Node = { kind: "", args: [], children: [] };
      if (parent) parent.children.push(node);
      else if (root) invalid();
      else root = node;
      stack.push(node);
    } else if (text === ")") {
      if (!stack.pop()?.kind) invalid();
    } else {
      if (!parent) invalid();
      budget.bytes -= 64;
      if (!parent.kind) parent.kind = text;
      else if (parent.args.length < 12) parent.args.push(text.startsWith('"') ? text.slice(1, -1) : text);
    }
    if (budget.bytes < 0) tooLarge();
  }
  if (
    !root ||
    stack.length ||
    !["kicad_pcb", "kicad_sch", "footprint", "module", "kicad_symbol_lib"].includes(root.kind)
  )
    return invalid();
  return root;
}

// Approximate circular arcs through KiCad's start, midpoint and end.
function arc([x, y]: Point, [u, v]: Point, [s, t]: Point): Point[] {
  const a = u - x,
    b = v - y,
    c = s - x,
    d = t - y;
  const den = 2 * (a * d - b * c);
  if (Math.abs(den) < 1e-8)
    return [
      [x, y],
      [u, v],
      [s, t],
    ];
  const cx = x + ((a * a + b * b) * d - (c * c + d * d) * b) / den;
  const cy = y + ((c * c + d * d) * a - (a * a + b * b) * c) / den;
  const start = Math.atan2(y - cy, x - cx),
    radius = Math.hypot(x - cx, y - cy);
  const tau = 2 * Math.PI;
  const offset = (px: number, py: number) => (Math.atan2(py - cy, px - cx) - start + tau) % tau;
  const end = offset(s, t);
  const sweep = offset(u, v) > end ? end - tau : end;
  return Array.from({ length: 17 }, (_, i) => [
    cx + radius * Math.cos(start + (sweep * i) / 16),
    cy + radius * Math.sin(start + (sweep * i) / 16),
  ]);
}

function shape(n: Node): Point[] {
  const pts = field(n, "pts");
  if (pts) return pts.children.filter((p) => p.kind === "xy").map(point);
  const start = field(n, "start") || field(n, "center"),
    end = field(n, "end");
  if (!start) return [];
  const [x, y] = point(start);
  if (n.kind.endsWith("circle")) {
    const radius = end ? Math.hypot(point(end)[0] - x, point(end)[1] - y) : number(value(n, "radius"));
    return Array.from({ length: 41 }, (_, i) => [
      x + radius * Math.cos((i * Math.PI) / 20),
      y + radius * Math.sin((i * Math.PI) / 20),
    ]);
  }
  if (!end) return [];
  const [u, v] = point(end),
    mid = field(n, "mid");
  if (mid) return arc([x, y], point(mid), [u, v]);
  if (/rect(angle)?$/.test(n.kind))
    return [
      [x, y],
      [u, y],
      [u, v],
      [x, v],
      [x, y],
    ];
  return [
    [x, y],
    [u, v],
  ];
}

export function plotKiCad(buffer: ArrayBuffer, limits: PreviewLimits, back = false) {
  const budget = { bytes: limits.maxMemoryBytes };
  const root = parse(buffer, budget);
  const footprint = root.kind === "footprint" || root.kind === "module";
  const library = root.kind === "kicad_symbol_lib";
  const board = root.kind === "kicad_pcb" || footprint;
  const lines: Stroke[] = [],
    labels: Label[] = [];
  const edge = "#9ff6cd",
    gold = "#f4c675",
    ink = "#fee2a3",
    wire = "#60e0ae";
  let left = Infinity,
    top = Infinity,
    right = -Infinity,
    bottom = -Infinity;
  const stroke = (points: Point[], color: string, width = 0.16, fill?: string) => {
    if (points.length < 2) return;
    budget.bytes -= 192 + points.length * 96;
    if (budget.bytes < 0 || lines.length >= limits.maxTriangles) tooLarge();
    for (const [x, y] of points) {
      left = Math.min(left, x - width / 2);
      right = Math.max(right, x + width / 2);
      top = Math.min(top, y - width / 2);
      bottom = Math.max(bottom, y + width / 2);
    }
    lines.push({ points, color, width, fill });
  };
  const label = (
    p: Point,
    s: string,
    color: string,
    height = 1.25,
    angle = 0,
    align: CanvasTextAlign = "center",
  ) => {
    if (s && labels.length < 3000)
      labels.push({ point: p, text: s.slice(0, 128), color, height, angle, align });
  };
  const side = back || (footprint && value(root, "layer") === "B.Cu") ? "B." : "F.";
  const boardPart = (n: Node, transform: Transform) => {
    const layer = value(n, "layer") || "";
    const at = field(n, "at");
    if ((n.kind === "pad" || n.kind === "via") && at) {
      const layers = field(n, "layers")?.args || [];
      if (n.kind === "pad" && !layers.some((l) => l === "*.Cu" || l === side + "Cu")) return;
      const [x, y] = transform(point(at)),
        size = field(n, "size")?.args;
      const w = number(size?.[0], 0.6),
        h = number(size?.[1], w);
      const a = radians(-number(at.args[2]));
      const delta = Math.max(w - h, 0) / 2;
      const dy = Math.max(h - w, 0) / 2;
      const dx1 = delta * Math.cos(a) - dy * Math.sin(a),
        dy1 = delta * Math.sin(a) + dy * Math.cos(a);
      if (footprint && ["rect", "roundrect"].includes(n.args[2])) {
        const corners: Point[] = [
          [-w / 2, -h / 2],
          [w / 2, -h / 2],
          [w / 2, h / 2],
          [-w / 2, h / 2],
          [-w / 2, -h / 2],
        ];
        stroke(corners.map(placement(at)), gold, 0.01, gold);
      } else
        stroke(
          [
            [x - dx1, y - dy1],
            [x + dx1, y + dy1],
          ],
          n.kind === "pad" ? gold : "#99dbb1",
          Math.min(w, h),
        );
      const drill = field(n, "drill")?.args.find((v) => v !== "oval");
      if (drill)
        stroke(
          [
            [x, y],
            [x, y],
          ],
          "#071923",
          number(drill),
        );
    } else if (
      layer === "Edge.Cuts" ||
      layer === side + "SilkS" ||
      layer === side + "Cu" ||
      (footprint && [side + "Fab", side + "CrtYd", side + "Mask", side + "Paste"].includes(layer))
    ) {
      const outline = layer === "Edge.Cuts";
      const copper = layer.endsWith(".Cu");
      const width = number(value(n, "width") ?? value(field(n, "stroke") || n, "width"), 0.14);
      const points = shape(n).map(transform);
      if (n.kind.endsWith("poly") && points.length) points.push(points[0]);
      stroke(
        points,
        outline ? edge : copper ? "#49bd93" : layer.endsWith(".CrtYd") ? "#62988c" : "#f1f7fc",
        width,
      );
      if (at && n.kind === "gr_text") {
        const effects = field(n, "effects") || n;
        const size = field(field(effects, "font") || effects, "size");
        const justify = field(effects, "justify")?.args || [];
        const align = justify.includes("left") ? "left" : justify.includes("right") ? "right" : "center";
        label(
          transform(point(at)),
          n.args[0],
          "#e3f6e8",
          number(size?.args[0], 1),
          number(at.args[2]),
          align,
        );
      }
    }
  };

  let caption = "";
  if (footprint) {
    // Draw pads last so fabrication and courtyard lines don't cover them.
    for (const n of root.children) if (n.kind !== "pad") boardPart(n, identity);
    for (const n of root.children) if (n.kind === "pad") boardPart(n, identity);
  } else if (board) {
    for (const n of root.children) if (n.kind !== "footprint") boardPart(n, identity);
    for (const n of root.children) {
      const at = field(n, "at");
      if (n.kind !== "footprint" || !at) continue;
      const transform = placement(at);
      for (const part of n.children) boardPart(part, transform);
    }
  } else {
    const symbols = new Map<string, Node>();
    for (const s of (library ? root : field(root, "lib_symbols"))?.children || []) {
      if (s.kind === "symbol") symbols.set(s.args[0], s);
    }
    // A library has definitions rather than schematic placements. Display a
    // representative symbol at the origin using its embedded primitives only.
    let entries = root.children;
    if (library) {
      const drawable = Array.from(symbols.values()).filter((s) =>
        s.children.some((body) => body.kind === "symbol" && body.children.length),
      );
      const representative = drawable.find((s) => !field(s, "power")) ?? drawable[0] ?? invalid();
      const name = representative.args[0];
      caption = name.slice(0, 24) + " · " + symbols.size + (symbols.size === 1 ? " symbol" : " symbols");
      entries = [
        {
          kind: "symbol",
          args: [],
          children: [
            { kind: "at", args: ["0", "0"], children: [] },
            { kind: "lib_id", args: [name], children: [] },
          ],
        },
      ];
    }
    for (const n of entries) {
      const at = field(n, "at");
      if (n.kind === "wire" || n.kind === "bus") stroke(shape(n), wire, n.kind === "bus" ? 0.5 : 0.2);
      if (!at) continue;
      const [x, y] = point(at);
      if (n.kind === "junction")
        stroke(
          [
            [x, y],
            [x, y],
          ],
          wire,
          0.8,
        );
      if (n.kind === "text" || n.kind.endsWith("label")) label([x, y], n.args[0], "#a5e8ff");
      if (n.kind === "sheet") {
        const [w, h] = point(field(n, "size") || n);
        stroke(
          [
            [x, y],
            [x + w, y],
            [x + w, y + h],
            [x, y + h],
            [x, y],
          ],
          "#91bdfc",
          0.3,
          "#19324a",
        );
      }
      if (n.kind !== "symbol" && n.kind !== "sheet") continue;
      const transform = placement(at, true, value(n, "mirror"));
      const unit = value(n, "unit") || "1",
        style = value(n, "body_style") || value(n, "convert") || "1";
      const symbol = symbols.get(value(n, "lib_id") || "");
      const before = lines.length;
      for (const body of symbol?.children || []) {
        if (body.kind !== "symbol") continue;
        const part = /_(\d+)_(\d+)$/.exec(body.args[0]);
        if (part && (!["0", unit].includes(part[1]) || !["0", style].includes(part[2]))) continue;
        for (const item of body.children) {
          const pin = field(item, "at");
          if (item.kind === "pin" && pin) {
            const [u, v] = point(pin);
            const a = radians(number(pin.args[2])),
              length = number(value(item, "length"));
            stroke(
              [transform([u, v]), transform([u + length * Math.cos(a), v + length * Math.sin(a)])],
              "#ef9081",
            );
          } else {
            stroke(shape(item).map(transform), ink, 0.24);
          }
        }
      }
      if (!library && n.kind === "symbol" && before === lines.length)
        stroke(
          [
            [x - 1, y],
            [x + 1, y],
          ],
          ink,
          1,
        );
      for (const prop of n.children) {
        if (
          prop.kind !== "property" ||
          !["Reference", "Value", "Sheetname", "Sheet name"].includes(prop.args[0]) ||
          value(prop, "hide") === "yes" ||
          prop.args[1]?.startsWith("#")
        )
          continue;
        label(point(field(prop, "at") || at), prop.args[1], prop.args[0] === "Reference" ? "#c3defc" : ink);
      }
    }
  }
  if (!lines.length) invalid();
  return { board, lines, labels, left, top, right, bottom, caption };
}

export function renderKiCad(
  buffer: ArrayBuffer,
  limits: PreviewLimits,
  width: number,
  height: number,
  back: boolean,
) {
  if (typeof OffscreenCanvas === "undefined")
    throw new PreviewParseError("browser_unsupported", "Canvas unavailable");
  const plot = plotKiCad(
    buffer,
    { ...limits, maxMemoryBytes: limits.maxMemoryBytes - width * height * 8 },
    back,
  );
  const canvas = new OffscreenCanvas(width, height);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new PreviewParseError("browser_unsupported", "Canvas unavailable");
  const { board, lines, labels, left, top, right, bottom } = plot;
  ctx.fillStyle = board ? "#0c2826" : "#101e30";
  ctx.fillRect(0, 0, width, height);
  const plotHeight = plot.caption ? height * 0.82 : height;
  if (plot.caption) {
    ctx.fillStyle = "#bae6fd";
    ctx.textAlign = "center";
    ctx.font = "500 " + Math.round(height * 0.078) + "px sans-serif";
    ctx.fillText(plot.caption, width / 2, height * 0.94, width * 0.94);
  }
  const scale = Math.min(width / Math.max(1, right - left), plotHeight / Math.max(1, bottom - top)) * 0.88;
  ctx.translate(width / 2, plotHeight / 2);
  ctx.scale(back && board ? -scale : scale, scale);
  ctx.translate(-(left + right) / 2, -(top + bottom) / 2);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const line of lines) {
    ctx.beginPath();
    const [x, y] = line.points[0];
    const strokeWidth = Math.max(line.width, 1 / scale);
    // Round pads, vias and junctions are represented by coincident endpoints.
    // Some canvas backends omit a zero-length stroke even with round caps.
    if (line.points.length === 2 && x === line.points[1][0] && y === line.points[1][1]) {
      ctx.arc(x, y, strokeWidth / 2, 0, Math.PI * 2);
      ctx.fillStyle = line.color;
      ctx.fill();
      continue;
    }
    ctx.moveTo(x, y);
    for (let i = 1; i < line.points.length; i++) ctx.lineTo(...line.points[i]);
    if (line.fill) {
      ctx.fillStyle = line.fill;
      ctx.fill();
    }
    ctx.lineWidth = strokeWidth;
    ctx.strokeStyle = line.color;
    ctx.stroke();
  }
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const {
    point: [x, y],
    text,
    color,
    height,
    angle,
    align,
  } of labels) {
    if (height * scale < 5 || height > 100) continue;
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(radians(-angle));
    if (back && board) ctx.scale(-1, 1);
    ctx.textAlign = align;
    ctx.font = height + "px sans-serif";
    ctx.fillStyle = color;
    const rows = text.split("\\n");
    rows.forEach((row, i) => ctx.fillText(row, 0, (i - (rows.length - 1) / 2) * height * 1.35));
    ctx.restore();
  }
  return ctx.getImageData(0, 0, width, height);
}
