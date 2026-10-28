import { describe, expect, it } from "vitest";
import { readPlateDownload } from "./plateApi";

const identity = "a".repeat(64);
const headers = { "Content-Type": "model/3mf", "Content-Length": "3", "X-MakersVault-Plate-Identity": identity };

describe("bounded exact-version plate download", () => {
  it("uses only a fixed safe filename from the server's derived identity", async () => {
    const value = await readPlateDownload(new Response(new Uint8Array([1, 2, 3]), { headers: { ...headers, "Content-Disposition": 'attachment; filename="../../evil.html"' } }));
    expect(value.filename).toBe(`plate-${identity}.3mf`);
    expect(value.blob.type).toBe("model/3mf");
    expect([...new Uint8Array(await value.blob.arrayBuffer())]).toEqual([1, 2, 3]);
  });
  it.each([
    { "Content-Length": "0" }, { "Content-Length": "268435457" }, { "Content-Length": "3e0" },
    { "X-MakersVault-Plate-Identity": "../unsafe" }, { "Content-Type": "text/html" },
  ])("refuses unbounded or unexpected download metadata: %j", async patch => {
    await expect(readPlateDownload(new Response("abc", { headers: { ...headers, ...patch } }))).rejects.toThrow("Invalid or oversized");
  });
  it("refuses truncated and longer-than-declared bytes", async () => {
    await expect(readPlateDownload(new Response("ab", { headers }))).rejects.toThrow("interrupted");
    await expect(readPlateDownload(new Response("abcd", { headers }))).rejects.toThrow("declared size");
  });
  it("cancels a pending stream when the user cancels the operation", async () => {
    let cancelled = false;
    const stream = new ReadableStream<Uint8Array>({ cancel() { cancelled = true; } });
    const controller = new AbortController();
    const pending = readPlateDownload(new Response(stream, { headers }), controller.signal);
    controller.abort();
    await expect(pending).rejects.toThrow();
    expect(cancelled).toBe(true);
  });
});
