// Bound downloaded bytes while streaming, not after allocating an entire model.
export async function fetchPreviewBytes(url: string, maxBytes: number, signal: AbortSignal): Promise<ArrayBuffer> {
  if (signal.aborted) throw new DOMException("Preview cancelled", "AbortError");
  const response = await fetch(url, {signal});
  if (response.status === 413) throw new RangeError("Preview file-size budget exceeded");
  if (!response.ok) throw new Error(`Preview fetch failed: ${response.status}`);
  const length = Number(response.headers.get("content-length"));
  if (Number.isFinite(length) && length > maxBytes) {
    await response.body?.cancel();
    throw new RangeError("Preview file-size budget exceeded");
  }
  if (!response.body) throw new Error("Streaming preview downloads are unavailable");
  const reader = response.body.getReader(), chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      if (signal.aborted) throw new DOMException("Preview cancelled", "AbortError");
      const {done,value} = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > maxBytes) throw new RangeError("Preview file-size budget exceeded");
      chunks.push(value);
    }
    const result = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) { result.set(chunk,offset); offset += chunk.byteLength; }
    return result.buffer;
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally { reader.releaseLock(); }
}
