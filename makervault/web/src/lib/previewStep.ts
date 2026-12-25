import occtFactory from "virtual:makersvault-occt";
import wasmUrl from "occt-import-js/dist/occt-import-js.wasm?url";
import { capWasmMemory } from "./wasmMemory";
import { PreviewParseError, type PreviewLimits, type ParsedGeometry } from "./previewTypes";

type Mesh = {attributes:{position:{array:number[]}};index:{array:number[]}};
export async function parseStep(buffer: ArrayBuffer, limits: PreviewLimits): Promise<ParsedGeometry> {
  // Reserve half for the WASM heap, half for input/JS mesh arrays and result copies.
  const heapLimit=Math.floor(Math.min(limits.maxMemoryBytes,256*1024**2)/2/65536)*65536;
  const response=await fetch(wasmUrl, {credentials:"omit"});
  if(!response.ok) throw new PreviewParseError("browser_unsupported","STEP converter could not load");
  const wasm=capWasmMemory(new Uint8Array(await response.arrayBuffer()),heapLimit);
  const remaining=limits.maxMemoryBytes-heapLimit-buffer.byteLength-wasm.byteLength*2;
  if(remaining<=0) throw new PreviewParseError("memory_budget","STEP exceeds the conversion memory budget");
  const occt=await occtFactory({wasmBinary:wasm,maxMemoryBytes:heapLimit,maxOutputValues:Math.floor(remaining/48),print:()=>{},printErr:()=>{}});
  let result: {success:boolean;meshes:Mesh[]};
  try {
    result=occt.ReadStepFile(new Uint8Array(buffer), {linearUnit:"millimeter",linearDeflectionType:"bounding_box_ratio",linearDeflection:0.002,angularDeflection:0.5});
  } catch (error) {
    if(error instanceof Error && error.message === "makersvault_step_memory_budget") throw new PreviewParseError("memory_budget","STEP output exceeds the memory budget");
    throw new PreviewParseError("malformed_step","STEP conversion failed within the bounded worker");
  }
  if(!result.success || !result.meshes?.length) throw new PreviewParseError("malformed_step","STEP contains no readable solid geometry");
  let vertexValues=0,indexValues=0;
  for(const mesh of result.meshes) {
    vertexValues+=mesh.attributes.position.array.length;indexValues+=mesh.index.array.length;
    if(indexValues/3>limits.maxTriangles) throw new PreviewParseError("too_many_triangles","STEP exceeds the triangle budget");
    if(heapLimit+buffer.byteLength+wasm.byteLength+(vertexValues+indexValues)*24>limits.maxMemoryBytes) throw new PreviewParseError("memory_budget","STEP geometry exceeds the memory budget");
  }
  if(vertexValues%3 || indexValues%3 || !indexValues) throw new PreviewParseError("malformed_step","STEP returned incomplete geometry");
  const positions=new Float32Array(vertexValues),indices=new Uint32Array(indexValues);
  let p=0,t=0;
  for(const mesh of result.meshes) {
    const values=mesh.attributes.position.array;
    for(const value of values) if(!Number.isFinite(value) || Math.abs(value)>3.4e38) throw new PreviewParseError("malformed_step","STEP returned invalid coordinates");
    positions.set(values,p);
    for(const value of mesh.index.array) {
      if(!Number.isSafeInteger(value) || value<0 || value*3>=values.length) throw new PreviewParseError("malformed_step","STEP returned invalid indices");
      indices[t++]=p/3+value;
    }
    p+=values.length;
  }
  return {positions,indices,triangleCount:indices.length/3};
}
