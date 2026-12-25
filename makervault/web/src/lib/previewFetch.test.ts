import {afterEach, describe, expect, it, vi} from "vitest";
import {fetchPreviewBytes} from "./previewFetch";

afterEach(()=>vi.unstubAllGlobals());
const signal=()=>new AbortController().signal;
describe("bounded preview download",()=>{
  it("recognizes a drawing rejected before decompression",async()=>{
    vi.stubGlobal("fetch",vi.fn().mockResolvedValue(new Response(null,{status:413})));
    await expect(fetchPreviewBytes("/drawing",5,signal())).rejects.toThrow(RangeError);
  });
  it("assembles streamed chunks within the limit",async()=>{
    vi.stubGlobal("fetch",vi.fn().mockResolvedValue(new Response(new ReadableStream({start(c){c.enqueue(new Uint8Array([1,2]));c.enqueue(new Uint8Array([3]));c.close();}}))));
    expect(new Uint8Array(await fetchPreviewBytes("/model",3,signal()))).toEqual(new Uint8Array([1,2,3]));
  });
  it("rejects an oversized declared length without reading the stream",async()=>{
    const cancel=vi.fn();
    vi.stubGlobal("fetch",vi.fn().mockResolvedValue(new Response(new ReadableStream({cancel}),{headers:{"Content-Length":"1000"}})));
    await expect(fetchPreviewBytes("/model",5,signal())).rejects.toThrow(RangeError);
    expect(cancel).toHaveBeenCalledOnce();
  });
  it.each([undefined,"1"])("checks actual bytes when length is absent or misleading (%s)",async(length)=>{
    const cancel=vi.fn();
    vi.stubGlobal("fetch",vi.fn().mockResolvedValue(new Response(new ReadableStream({start(c){c.enqueue(new Uint8Array(6));},cancel}),{headers:length?{"Content-Length":length}:{}})));
    await expect(fetchPreviewBytes("/model",5,signal())).rejects.toThrow(RangeError);
    expect(cancel).toHaveBeenCalledOnce();
  });
  it("propagates truncated transfers and cancels the reader",async()=>{
    vi.stubGlobal("fetch",vi.fn().mockResolvedValue(new Response(new ReadableStream({start(c){c.enqueue(new Uint8Array([1]));c.error(new Error("connection closed"));}}))));
    await expect(fetchPreviewBytes("/model",5,signal())).rejects.toThrow("connection closed");
  });
});
