import { unzipSync } from "fflate";
import { Matrix4 } from "three/src/math/Matrix4.js";
import { Vector3 } from "three/src/math/Vector3.js";
import { PreviewParseError, type ParsedGeometry, type PreviewLimits } from "./previewTypes";

const malformed = (message: string): never => { throw new PreviewParseError("malformed_3mf", message); };
type Attributes = Record<string, string>;
type Ref = { id: string; path?: string; transform: Matrix4 };
type ModelObject = { positions: number[]; indices: number[]; components: Ref[] };
type Model = { objects: Map<string, ModelObject>; build: Ref[]; unit: number };
const decimal = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;

function decodeAttribute(value: string) {
  if (value.includes("<") || /&[^;]*(?:$|&)/.test(value)) malformed("3MF has an invalid XML attribute");
  return value.replace(/&([^;]*);/g, (_, name: string) => {
    const named: Record<string,string> = {amp:"&",lt:"<",gt:">",quot:'"',apos:"'"};
    if (Object.prototype.hasOwnProperty.call(named, name)) return named[name];
    const number = /^#x[\da-f]+$/i.test(name) ? parseInt(name.slice(2),16) : /^#\d+$/.test(name) ? Number(name.slice(1)) : NaN;
    if (!Number.isInteger(number) || number < 32 || number > 0x10ffff || (number >= 0xd800 && number <= 0xdfff)) return malformed("3MF has an unsupported XML entity");
    return String.fromCodePoint(number);
  });
}

// A bounded structural XML reader, not HTML parsing or code execution. No DTD,
// entity expansion, external resource fetch, DOM, image or texture allocation.
function visitXml(xml: string, visit: (name: string, attrs: Attributes, parents: string[], closing: boolean) => void) {
  const stack: string[] = [];
  let index = 0, roots = 0;
  while (index < xml.length) {
    const start = xml.indexOf("<", index);
    if (!stack.length && xml.slice(index,start < 0 ? xml.length : start).trim()) malformed("3MF XML has text outside its root");
    if (start < 0) break;
    if (xml.startsWith("<!--",start) || xml.startsWith("<?",start) || xml.startsWith("<![CDATA[",start)) {
      if (!stack.length && xml.startsWith("<![CDATA[",start)) malformed("3MF XML has data outside its root");
      const terminator = xml.startsWith("<!--",start) ? "-->" : xml.startsWith("<?",start) ? "?>" : "]]>";
      const end = xml.indexOf(terminator,start+2);
      if (end < 0) malformed("3MF XML is truncated");
      index = end + terminator.length; continue;
    }
    if (xml.startsWith("<!",start)) malformed("3MF XML declarations/entities are not supported");
    let end = start + 1, quote = "";
    for (; end < xml.length; end++) {
      const c = xml[end];
      if (quote) { if (c === quote) quote = ""; }
      else if (c === '"' || c === "'") quote = c;
      else if (c === ">") break;
    }
    if (end === xml.length) malformed("3MF XML is truncated");
    const token = xml.slice(start+1,end), closing = token.startsWith("/"), selfClosing = /\/\s*$/.test(token);
    const match = /^\/?([a-zA-Z_][\w:.-]*)/.exec(token);
    if (!match) malformed("3MF XML has an invalid tag");
    const qualified = match![1], name = qualified.split(":").pop()!;
    let body = token.slice(match![0].length);
    if (closing) {
      if (body.trim() || stack.pop() !== qualified) malformed("3MF XML tags do not match");
      visit(name, Object.create(null), stack.map(s=>s.split(":").pop()!), true);
    } else {
      if (!stack.length && ++roots > 1) malformed("3MF XML has multiple roots");
      if (selfClosing) body = body.replace(/\/\s*$/, "");
      const attrs: Attributes = Object.create(null);
      const pattern = /\s+([a-zA-Z_][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')/gy;
      let cursor = 0;
      while (cursor < body.length && body.slice(cursor).trim()) {
        pattern.lastIndex = cursor;
        const attr = pattern.exec(body);
        if (!attr) malformed("3MF XML has invalid attributes");
        // Local names allow production-extension p:path, without executing it.
        const key = attr![1].split(":").pop()!;
        if (!attr![1].startsWith("xmlns") && Object.prototype.hasOwnProperty.call(attrs,key)) malformed("3MF XML has ambiguous attributes");
        if (!attr![1].startsWith("xmlns")) attrs[key] = decodeAttribute(attr![2] ?? attr![3]);
        cursor = pattern.lastIndex;
      }
      const parents = stack.map(s=>s.split(":").pop()!);
      visit(name,attrs,parents,false);
      if (selfClosing) visit(name,Object.create(null),parents,true);
      else { stack.push(qualified); if (stack.length > 64) malformed("3MF XML is nested too deeply"); }
    }
    index = end + 1;
  }
  if (stack.length || roots !== 1) malformed("3MF XML is incomplete");
}

function number(attrs: Attributes, key: string, integer = false) {
  const raw = attrs[key];
  if (raw === undefined || !raw.trim()) return malformed(`3MF is missing ${key}`);
  if (!decimal.test(raw.trim()) || (integer && !/^\+?\d+$/.test(raw.trim()))) return malformed(`3MF has invalid ${key}`);
  const value = Number(raw);
  if (!Number.isFinite(value) || (integer && (!Number.isSafeInteger(value) || value < 0))) return malformed(`3MF has invalid ${key}`);
  return value;
}
function reference(attrs: Attributes): Ref {
  const id = String(number(attrs,"objectid",true));
  const transform = new Matrix4();
  if (attrs.transform !== undefined) {
    const parts = attrs.transform.trim().split(/\s+/), p = parts.map(Number);
    if (p.length !== 12 || !parts.every(value=>decimal.test(value)) || !p.every(Number.isFinite)) malformed("3MF has an invalid transform");
    transform.set(p[0],p[3],p[6],p[9],p[1],p[4],p[7],p[10],p[2],p[5],p[8],p[11],0,0,0,1);
  }
  return {id,transform,path:attrs.path};
}
function archivePath(value: string, base = "") {
  if (/[\\\x00-\x1f?#]/.test(value) || /^[\w+.-]+:/.test(value)) return malformed("3MF reference is not an archive path");
  const parts = (value.startsWith("/") ? [] : base.split("/").slice(0,-1));
  for (const segment of value.split("/")) {
    if (!segment || segment === ".") continue;
    if (segment === "..") { if (!parts.length) malformed("3MF reference escapes the archive"); parts.pop(); }
    else parts.push(segment);
  }
  return parts.join("/");
}
function referencePath(value: string, base = "") {
  let decoded: string;
  try { decoded = decodeURIComponent(value); } catch { return malformed("3MF reference has invalid URI encoding"); }
  return archivePath(decoded,base);
}

export function parse3mf(buffer: ArrayBuffer, limits: PreviewLimits): ParsedGeometry {
  if (buffer.byteLength > limits.maxBytes) throw new PreviewParseError("file_too_large","3MF exceeds the file-size budget");
  let expanded = 0, entryCount = 0, retainedBytes = 0;
  const names = new Set<string>();
  let archive: Record<string, Uint8Array>;
  try {
    archive = unzipSync(new Uint8Array(buffer), {filter: entry => {
      // fflate invokes this before allocating/inflating the entry.
      if (++entryCount > limits.maxEntries) throw new PreviewParseError("archive_entries","3MF exceeds the archive-entry budget");
      expanded += entry.originalSize;
      if (!Number.isSafeInteger(expanded) || expanded > limits.maxExpandedBytes) throw new PreviewParseError("archive_expanded","3MF exceeds the expanded-data budget");
      const path = archivePath(entry.name);
      if (names.has(path)) malformed("3MF contains duplicate archive paths");
      names.add(path);
      const selected = /\.model$/i.test(path) || path === "_rels/.rels";
      if (selected) {
        retainedBytes += entry.originalSize;
        if (retainedBytes * 3 > limits.maxMemoryBytes) throw new PreviewParseError("memory_budget","3MF exceeds the preview memory budget");
      }
      return selected;
    }});
  } catch (error) {
    if (error instanceof PreviewParseError) throw error;
    return malformed("3MF archive could not be read");
  }
  const models = new Map<string, Model>();
  let retainedValues = 0, retainedTriangles = 0, primary: string | undefined;
  const checkMemory = (extra = 0) => {
    // JS source arrays, XML/ZIP bytes, output positions/normals/indices and slack.
    if (retainedBytes * 3 + retainedValues * 16 + extra > limits.maxMemoryBytes) throw new PreviewParseError("memory_budget","3MF exceeds the preview memory budget");
  };
  checkMemory();
  const decoder = new TextDecoder("utf-8", {fatal:true});
  for (const [rawPath, data] of Object.entries(archive)) {
    const path = archivePath(rawPath);
    let xml: string;
    try { xml = decoder.decode(data); } catch { return malformed("3MF XML is not valid UTF-8"); }
    if (path === "_rels/.rels") {
      visitXml(xml,(name,attrs,_parents,closing) => {
        if (!closing && name === "Relationship" && attrs.Type?.endsWith("/3dmodel")) {
          if (attrs.TargetMode === "External" || !attrs.Target || primary) malformed("3MF has an invalid primary model relationship");
          primary = referencePath(attrs.Target);
        }
      });
      continue;
    }
    const model: Model = {objects:new Map(),build:[],unit:1};
    let current: ModelObject | null = null;
    visitXml(xml,(name,attrs,parents,closing) => {
      const parent = parents[parents.length-1];
      if (closing) { if (name === "object" && parent === "resources") current = null; return; }
      if (!parents.length) {
        if (name !== "model") malformed("3MF part is not a model");
        const units: Record<string,number> = {micron:0.001,millimeter:1,centimeter:10,inch:25.4,foot:304.8,meter:1000};
        const unit = attrs.unit || "millimeter";
        if (!Object.prototype.hasOwnProperty.call(units,unit)) malformed("3MF has unknown units");
        model.unit = units[unit];
      } else if (name === "object" && parent === "resources") {
        const id = String(number(attrs,"id",true));
        if (model.objects.has(id)) malformed("3MF contains duplicate object IDs");
        current = {positions:[],indices:[],components:[]}; model.objects.set(id,current);
      } else if (current && name === "vertex" && parent === "vertices") {
        retainedValues += 3; checkMemory();
        current.positions.push(number(attrs,"x"),number(attrs,"y"),number(attrs,"z"));
      } else if (current && name === "triangle" && parent === "triangles") {
        if (++retainedTriangles > limits.maxTriangles) throw new PreviewParseError("too_many_triangles","3MF exceeds the triangle budget");
        retainedValues += 3; checkMemory();
        current.indices.push(number(attrs,"v1",true),number(attrs,"v2",true),number(attrs,"v3",true));
      } else if (current && name === "component" && parent === "components") {
        retainedValues += 32; checkMemory(); current.components.push(reference(attrs));
      } else if (name === "item" && parent === "build") {
        retainedValues += 32; checkMemory(); model.build.push(reference(attrs));
      }
    });
    for (const object of model.objects.values()) {
      if (object.components.length && object.indices.length) malformed("3MF object combines mesh and components");
      if (object.indices.some(i=>i*3+2>=object.positions.length)) malformed("3MF triangle references a missing vertex");
    }
    models.set(path,model);
  }
  primary ??= models.has("3D/3dmodel.model") ? "3D/3dmodel.model" : models.size === 1 ? models.keys().next().value : undefined;
  if (!primary || !models.has(primary)) return malformed("3MF primary model is missing");
  const positions: number[] = [], indices: number[] = [];
  let visits = 0;
  const instantiate = (path: string, id: string, matrix: Matrix4, stack: Set<string>) => {
    const key = `${path}#${id}`;
    if (stack.size >= 64 || stack.has(key) || ++visits > Math.max(1000,limits.maxTriangles)) malformed("3MF component references are cyclic or too complex");
    const model = models.get(path), object = model?.objects.get(id);
    if (!model || !object) return malformed("3MF references a missing object");
    stack.add(key);
    if ((indices.length + object.indices.length)/3 > limits.maxTriangles) throw new PreviewParseError("too_many_triangles","3MF instances exceed the triangle budget");
    checkMemory((positions.length+object.positions.length)*24+(indices.length+object.indices.length)*16);
    const offset = positions.length/3;
    const vertex = new Vector3();
    for (let i=0;i<object.positions.length;i+=3) {
      vertex.set(object.positions[i],object.positions[i+1],object.positions[i+2]).applyMatrix4(matrix);
      if (![vertex.x,vertex.y,vertex.z].every(v=>Number.isFinite(v) && Math.abs(v)<=3.4e38)) malformed("3MF has invalid transformed coordinates");
      positions.push(vertex.x,vertex.y,vertex.z);
    }
    for (const index of object.indices) indices.push(offset+index);
    for (const ref of object.components) {
      const childPath = ref.path ? referencePath(ref.path,path) : path;
      const childUnit = models.get(childPath)?.unit;
      if (!childUnit) malformed("3MF references a missing model part");
      const next = matrix.clone().multiply(ref.transform).scale(new Vector3().setScalar(childUnit! / model.unit));
      instantiate(childPath,ref.id,next,stack);
    }
    stack.delete(key);
  };
  const root = models.get(primary)!;
  for (const ref of root.build) {
    const target = ref.path ? referencePath(ref.path,primary) : primary;
    const scale = models.get(target)?.unit;
    if (!scale) malformed("3MF build references a missing model");
    const matrix = new Matrix4().makeScale(root.unit,root.unit,root.unit).multiply(ref.transform).scale(new Vector3().setScalar(scale! / root.unit));
    instantiate(target,ref.id,matrix,new Set());
  }
  if (!indices.length) return malformed("3MF build contains no readable triangles");
  return {positions:Float32Array.from(positions),indices:Uint32Array.from(indices),triangleCount:indices.length/3};
}
