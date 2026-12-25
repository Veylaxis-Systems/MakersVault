// Lower a module's declared memory maximum before compilation, so even direct
// memory.grow instructions cannot exceed the selected worker budget.
export function capWasmMemory(input: Uint8Array, maxBytes: number): Uint8Array {
  if (!Number.isSafeInteger(maxBytes) || maxBytes < 65536 || input.length < 8 ||
      ![0,97,115,109,1,0,0,0].every((byte,i)=>input[i]===byte)) throw new Error("Invalid bounded WASM module");
  let offset=8;
  const read = () => {
    let result=0;
    for(let n=0;n<5;n++) {
      const value=input[offset++];
      if(value===undefined) throw new Error("Truncated WASM integer");
      result+=(value&127)*2**(7*n);
      if(!(value&128)) { if(result>0xffffffff) throw new Error("Invalid WASM integer"); return result; }
    }
    throw new Error("Invalid WASM integer");
  };
  const encode = (value: number) => {
    const bytes:number[]=[];
    do { const low=value&127; value=Math.floor(value/128); bytes.push(low|(value?128:0)); } while(value);
    return bytes;
  };
  while(offset<input.length) {
    const start=offset, id=input[offset++], length=read(), end=offset+length;
    if(end>input.length) throw new Error("Truncated WASM section");
    if(id===5) {
      if(read()!==1 || read()!==1) throw new Error("Expected one bounded WASM memory");
      const initial=read(), maximum=read(), cap=Math.min(maximum,Math.floor(maxBytes/65536));
      if(offset!==end || initial>cap) throw new Error("WASM initial memory exceeds the preview budget");
      const payload=[1,1,...encode(initial),...encode(cap)], section=[5,...encode(payload.length),...payload];
      const output=new Uint8Array(start+section.length+input.length-end);
      output.set(input.subarray(0,start));output.set(section,start);output.set(input.subarray(end),start+section.length);
      return output;
    }
    offset=end;
  }
  throw new Error("WASM memory declaration missing");
}
