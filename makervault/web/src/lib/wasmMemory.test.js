import {describe, expect, it} from "vitest";
import {readFileSync} from "node:fs";
import {createContext, runInContext} from "node:vm";
import {createRequire} from "node:module";
import {capWasmMemory} from "./wasmMemory";
import {patchOcctGlue} from "../../build/occt-csp.mjs";
const require=createRequire(import.meta.url);
const wasm=new Uint8Array(readFileSync(require.resolve('occt-import-js/dist/occt-import-js.wasm')));
const glue=readFileSync(require.resolve('occt-import-js'),'utf8');

describe("bounded CSP-compatible STEP runtime",()=>{
  it("rejects unexpected glue bytes instead of silently applying an unsafe patch",()=>{
    expect(()=>patchOcctGlue(glue+' ')).toThrow(/identity/);
  });
  it("caps an actual WASM module without changing its executable sections",()=>{
    const capped=capWasmMemory(wasm,64*1024**2);
    expect(WebAssembly.validate(capped)).toBe(true);
    expect(()=>capWasmMemory(wasm,65536)).toThrow(/initial memory/);
    expect(()=>capWasmMemory(wasm.slice(0,20),64*1024**2)).toThrow();
  });
  it("converts the real cube STEP with runtime JavaScript evaluation disabled",async()=>{
    const capped=capWasmMemory(wasm,64*1024**2);
    const context=createContext({console,TextDecoder,TextEncoder,Uint8Array,Uint32Array,ArrayBuffer,
      setTimeout,clearTimeout,wasm:capped}, {codeGeneration:{strings:false,wasm:true}});
    runInContext(patchOcctGlue(glue),context);
    const occt=await runInContext('occtimportjs({wasmBinary:wasm,maxMemoryBytes:67108864,maxOutputValues:100000,print:function(){},printErr:function(){}})',context);
    const input=new Uint8Array(readFileSync(require.resolve('occt-import-js/test/testfiles/simple-basic-cube/cube.stp')));
    const result=occt.ReadStepFile(input,null);
    expect(result.success).toBe(true);
    expect(result.meshes.length).toBeGreaterThan(0);
    expect(result.meshes.reduce((sum,m)=>sum+m.index.array.length/3,0)).toBe(12);
    expect(()=>runInContext('Function("return 1")()',context)).toThrow();
  });
  it("enforces the new maximum on memory.grow itself",async()=>{
    const module=new Uint8Array([0,97,115,109,1,0,0,0,5,4,1,1,1,4,7,7,1,3,109,101,109,2,0]);
    const {instance}=await WebAssembly.instantiate(capWasmMemory(module,2*65536));
    const memory=instance.exports.mem;
    expect(memory.grow(1)).toBe(1);
    expect(()=>memory.grow(1)).toThrow(RangeError);
  });
});
