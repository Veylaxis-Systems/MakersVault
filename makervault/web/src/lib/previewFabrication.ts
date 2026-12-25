import { parse, type GerberTree } from "@tracespace/parser";
import { plot, type PathSegment, type SimpleShape } from "@tracespace/plotter";
import { drillExtensions, summaryExtensions } from "./kiCadFormats";
import { PreviewParseError, type PreviewLimits } from "./previewTypes";

function invalid(): never {
  throw new PreviewParseError("invalid_geometry", "Unsupported or incomplete fabrication drawing");
}
function overBudget(): never {
  throw new PreviewParseError("memory_budget", "Fabrication drawing exceeds its preview budget");
}

// Plotting expands a single flash into all its aperture primitives. Charge for
// this before calling the plotter, including repeated uses of a complex macro.
function checkTools(tree: GerberTree, remaining: number, maxGraphics: number) {
  const macros = new Map<string, number>();
  const tools = new Map<string, number>();
  let tool = "",
    count = 0;
  for (const node of tree.children) {
    if (node.type === "toolMacro") {
      if (node.name in Object.prototype || node.children.length > 128) invalid();
      let cost = 0;
      for (const block of node.children) {
        if (block.type !== "macroPrimitive") continue;
        // These two variable-count primitives can allocate based on
        // arbitrary expressions. KiCad RoundRect and FreePoly use fixed counts.
        if (block.code === "5" || block.code === "6") invalid();
        cost += 1024 + block.parameters.length * 160;
      }
      macros.set(node.name, cost);
    } else if (node.type === "toolDefinition") {
      const shape = node.shape;
      let cost = 512;
      if (shape.type === "polygon") {
        if (!Number.isInteger(shape.vertices) || shape.vertices < 3 || shape.vertices > 64) invalid();
        cost += shape.vertices * 160;
      } else if (shape.type === "macroShape") {
        cost = macros.get(shape.name) || invalid();
      }
      tool = node.code;
      tools.set(tool, cost);
    } else if (node.type === "toolChange") {
      tool = node.code;
    } else if (node.type === "graphic") {
      if (++count > maxGraphics) overBudget();
      if (node.graphic === "shape" || node.graphic === null) remaining -= tools.get(tool) ?? 0;
      if (remaining < 0) overBudget();
    } else if (
      node.type === "stepRepeat" ||
      (node.type === "coordinateFormat" && node.mode === "incremental") ||
      (node.type === "loadPolarity" && node.polarity === "clear")
    ) {
      // The plotter would silently discard these operations.
      invalid();
    }
  }
  if (!tree.children.some((n) => n.type === "done")) invalid();
}

export function fabricationPlot(source: string, limits: PreviewLimits, drill: boolean) {
  // Bound parser tokens and syntax nodes independently of the upload size.
  let budget = limits.maxMemoryBytes - source.length * 10;
  let commands = 0,
    start = 0;
  for (let i = 0; i < source.length; i++) {
    if (source[i] === "*" || source[i] === "\n") {
      if (source[i] === "*" || drill) {
        budget -= 1408;
        if (budget < 0 || ++commands > 90000) overBudget();
      }
      start = i;
    }
    if (i - start > 4096) overBudget();
  }
  if (budget < 0) overBudget();
  if (/\d{24}|[\x00-\x08]/.test(source)) invalid();
  const tree = parse(source);
  if (tree.filetype !== (drill ? "drill" : "gerber")) invalid();
  checkTools(tree, budget, limits.maxTriangles);
  const image = plot(tree);
  if (image.size.length !== 4) invalid();
  const [x0, y0, x1, y1] = image.size;
  if (
    !image.children.length ||
    !image.size.every((n) => Number.isFinite(n) && Math.abs(n) <= 1e6) ||
    !(x1 > x0 || y1 > y0)
  )
    invalid();
  return { graphics: image.children, x0, y0, x1, y1 };
}

type Context = OffscreenCanvasRenderingContext2D;
function trace(ctx: Context, segments: PathSegment[]) {
  let x = NaN,
    y = NaN;
  for (const part of segments) {
    const { start, end } = part;
    if (start[0] !== x || start[1] !== y) ctx.moveTo(start[0], start[1]);
    if (part.type === "arc") {
      ctx.arc(...part.center, part.radius, part.start[2], part.end[2], part.end[2] < part.start[2]);
    } else ctx.lineTo(...part.end);
    [x, y] = end;
  }
}

function flash(ctx: Context, shape: SimpleShape, minRadius: number) {
  ctx.beginPath();
  switch (shape.type) {
    case "circle":
      ctx.arc(shape.cx, shape.cy, Math.max(minRadius, shape.r), 0, Math.PI * 2);
      break;
    case "rectangle":
      ctx.roundRect(shape.x, shape.y, shape.xSize, shape.ySize, shape.r ?? 0);
      break;
    case "polygon":
      shape.points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      break;
    case "outline":
      trace(ctx, shape.segments);
      break;
  }
  ctx.fill("evenodd");
}

function layerColor(ext: string, source: string) {
  const fn = /TF\.FileFunction,([A-Za-z]+)/.exec(source)?.[1];
  if (fn === "Profile" || /^g(m\d|ko|ml)$/.test(ext)) return "#83f2ca";
  if (fn === "SolderMask" || /^g[tb]s$/.test(ext)) return "#55dfb3";
  if (fn === "SolderPaste" || /^g[tb]p$/.test(ext)) return "#a9cafa";
  if (fn === "Legend" || /^g[tb]o$/.test(ext)) return "#f0f6ff";
  return "#efbc72";
}

// Metadata-only files have no physical drawing. Use a small whitelist of
// numeric facts. Never follow paths from a project or Gerber job file.
export function summaryRows(source: string, ext: string): [string, string][] {
  if (source.length > 2 * 1024 ** 2) overBudget();
  const data = JSON.parse(source);
  const rows: [string, string][] = [];
  const valid = (n: unknown): n is number =>
    typeof n === "number" && Number.isFinite(n) && n >= 0 && n <= 1e5;
  const mm = (n: number) => String(Number(n.toFixed(3)));
  const count = (label: string, items: unknown) => {
    if (Array.isArray(items)) rows.push([label, String(items.length)]);
  };
  if (ext === "gbrjob") {
    const specs = data?.GeneralSpecs;
    const size = specs?.Size;
    if (valid(size?.X) && valid(size?.Y)) rows.push(["Board", mm(size.X) + " × " + mm(size.Y) + " mm"]);
    if (valid(specs?.LayerNumber)) rows.push(["Copper layers", String(specs.LayerNumber)]);
    if (valid(specs?.BoardThickness)) rows.push(["Thickness", mm(specs.BoardThickness) + " mm"]);
    count("Plot files", data?.FilesAttributes);
  } else if (ext === "kicad_pro") {
    count("Sheets", data?.sheets);
    count("Net classes", data?.net_settings?.classes);
    const rules = data?.board?.design_settings?.rules;
    if (valid(rules?.min_clearance)) rows.push(["Min clearance", mm(rules.min_clearance) + " mm"]);
    if (valid(rules?.min_track_width)) rows.push(["Min track", mm(rules.min_track_width) + " mm"]);
  } else if (ext === "kicad_prl") {
    if (valid(data?.board?.active_layer)) rows.push(["Active layer", String(data.board.active_layer)]);
    count("Hidden nets", data?.board?.hidden_nets);
    count("Hidden classes", data?.board?.hidden_netclasses);
    if (typeof data?.board?.auto_track_width === "boolean")
      rows.push(["Auto width", data.board.auto_track_width ? "On" : "Off"]);
  }
  if (!rows.length) invalid();
  return rows;
}

export function renderFabrication(
  buffer: ArrayBuffer,
  limits: PreviewLimits,
  width: number,
  height: number,
  ext: string,
) {
  if (typeof OffscreenCanvas === "undefined")
    throw new PreviewParseError("browser_unsupported", "Canvas unavailable");
  const maxMemoryBytes = limits.maxMemoryBytes - width * height * 8;
  if (buffer.byteLength > limits.maxBytes || buffer.byteLength * 10 > maxMemoryBytes) overBudget();
  const canvas = new OffscreenCanvas(width, height);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new PreviewParseError("browser_unsupported", "Canvas unavailable");
  const source = new TextDecoder("utf-8", { fatal: true }).decode(buffer);
  const drill = drillExtensions.has(ext);
  ctx.fillStyle = "#0b202b";
  ctx.fillRect(0, 0, width, height);
  if (summaryExtensions.has(ext)) {
    const rows = summaryRows(source, ext);
    ctx.scale(width / 512, height / 320);
    ctx.textBaseline = "middle";
    rows.forEach(([key, value], i) => {
      const y = 160 + (i - (rows.length - 1) / 2) * 65;
      ctx.textAlign = "left";
      ctx.fillStyle = "#b4cdde";
      ctx.font = "24px sans-serif";
      ctx.fillText(key, 32, y, 186);
      ctx.textAlign = "right";
      ctx.fillStyle = "#82eed1";
      ctx.font = "bold 26px sans-serif";
      ctx.fillText(value, 480, y, 250);
      if (i < rows.length - 1) {
        ctx.fillStyle = "#233d49";
        ctx.fillRect(32, y + 32, 448, 2);
      }
    });
    return ctx.getImageData(0, 0, width, height);
  }
  const { graphics, x0, y0, x1, y1 } = fabricationPlot(source, { ...limits, maxMemoryBytes }, drill);
  const scale = 0.88 * Math.min(width / (x1 - x0), height / (y1 - y0));
  if (!Number.isFinite(scale) || scale > 1e7) invalid();
  ctx.translate(width / 2, height / 2);
  ctx.scale(scale, -scale);
  ctx.translate(-(x0 + x1) / 2, -(y0 + y1) / 2);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const ink = drill ? "#79ddff" : layerColor(ext, source);
  ctx.strokeStyle = ctx.fillStyle = ink;
  for (const graphic of graphics) {
    if (graphic.type === "imageShape") {
      if (graphic.shape.type === "layeredShape") {
        for (const part of graphic.shape.shapes) {
          ctx.fillStyle = part.erase ? "#0b202b" : ink;
          flash(ctx, part, 0);
        }
        ctx.fillStyle = ink;
      } else flash(ctx, graphic.shape, drill ? 2.4 / scale : 0);
    } else {
      ctx.beginPath();
      trace(ctx, graphic.segments);
      if (graphic.type === "imageRegion") ctx.fill("evenodd");
      else {
        ctx.lineWidth = Math.max(graphic.width, (drill ? 4.8 : 2) / scale);
        ctx.stroke();
      }
    }
  }
  return ctx.getImageData(0, 0, width, height);
}
