import { getPreviewPolicy, type PreviewPolicy } from "./api";
import { fetchPreviewBytes } from "./previewFetch";

const limitKeys = {
  file_too_large: "maxBytes",
  too_many_triangles: "maxTriangles",
  archive_entries: "maxEntries",
  archive_expanded: "maxExpandedBytes",
  memory_budget: "maxMemoryBytes",
} as const;
export type LimitReason = keyof typeof limitKeys;
export function isPreviewLimit(reason?: string | null): reason is LimitReason {
  return !!reason && Object.prototype.hasOwnProperty.call(limitKeys, reason);
}

export type PreviewReason =
  | LimitReason
  | `deferred_${LimitReason}`
  | "browser_unsupported"
  | "cancelled"
  | "invalid_geometry"
  | "malformed_3mf"
  | "malformed_lightburn"
  | "malformed_obj"
  | "malformed_step"
  | "malformed_stl"
  | "step_manual_only"
  | "timeout"
  | "unsupported_type";

export class PreviewJobError extends Error {
  reason: PreviewReason;
  skipped: boolean;

  constructor(reason: PreviewReason, message: string, skipped = false) {
    super(message);
    this.name = "PreviewJobError";
    this.reason = reason;
    this.skipped = skipped;
  }
}

export class PreviewQueueFullError extends Error {}
// Coalesce overflow retries at the mounted cards. The shared worker queue
// only retains the configured number of job records.
export const PREVIEW_RETRY_MS = 350;

type Limits = {
  maxBytes: number;
  maxTriangles: number;
  maxExpandedBytes: number;
  maxEntries: number;
  maxMemoryBytes: number;
  timeoutMs: number;
};

type WorkerResult = {
  id: string;
  ok: boolean;
  image?: ImageData;
  pixels?: Uint8ClampedArray;
  geometry?: { positions: Float32Array; indices: Uint32Array; normals: Float32Array; triangleCount: number };
  reason?: PreviewReason;
  detail?: string;
};

export type PreviewGeometry = NonNullable<WorkerResult["geometry"]>;
type PreviewMode = "thumbnail" | "geometry" | "drawing";
type PreviewResult<T extends PreviewMode> = T extends "drawing" ? ImageData : T extends "thumbnail" ? Blob : PreviewGeometry;

type Priority = "interactive" | "normal" | "deferred";
type JobRecord<T> = {
  start: () => Promise<T>;
  resolve: (value: T) => void;
  reject: (error: unknown) => void;
  cancelled: boolean;
  priority: Priority;
  bytes: number;
};

let active = false;
const queue: JobRecord<unknown>[] = [];
const rank = { interactive: 0, normal: 1, deferred: 2 };
let scheduled: number | undefined;
let deferredAfter = 0;

function limitsFor(policy: PreviewPolicy, detail: boolean): Limits {
  return detail ? {
    maxBytes: policy.detail_max_bytes,
    maxTriangles: policy.detail_max_triangles,
    maxExpandedBytes: policy.detail_3mf_expanded_bytes,
    maxEntries: policy.detail_3mf_entries,
    maxMemoryBytes: policy.detail_memory_bytes,
    timeoutMs: policy.detail_timeout_seconds * 1000,
  } : {
    maxBytes: policy.automatic_max_bytes,
    maxTriangles: policy.automatic_max_triangles,
    maxExpandedBytes: policy.automatic_3mf_expanded_bytes,
    maxEntries: policy.automatic_3mf_entries,
    maxMemoryBytes: policy.automatic_memory_bytes,
    timeoutMs: policy.automatic_timeout_seconds * 1000,
  };
}

function compareJobs(a: JobRecord<unknown>, b: JobRecord<unknown>) {
  return rank[a.priority] - rank[b.priority] || (a.priority === "interactive" ? 0 : a.bytes - b.bytes);
}

function enqueue(record: JobRecord<unknown>, limit: number) {
  if (queue.length >= limit) {
    // A full queue of large cards must still admit a detail view or a smaller
    // visible card. Displaced cards use the same cancellable retry as overflow.
    const last = queue[queue.length - 1];
    const displaced = compareJobs(record, last) >= 0 ? record : last;
    if (displaced.priority === "normal") {
      deferredAfter = performance.now() + PREVIEW_RETRY_MS;
    }
    if (displaced === record) throw new PreviewQueueFullError("Preview queue is full");
    queue.pop()!.reject(new PreviewQueueFullError("Preview queue is full"));
  }
  queue.push(record);
  queue.sort(compareJobs);
  scheduleNext();
}

function scheduleNext() {
  if (active) return;
  // Batch cards reported together by IntersectionObserver. After overflow,
  // let normal cards retry before starting a more expensive background job.
  if (scheduled !== undefined) window.clearTimeout(scheduled);
  if (!queue.length) {
    scheduled = undefined;
    return;
  }
  const delay = queue[0].priority === "deferred" ? 30 + Math.max(0, deferredAfter - performance.now()) : 0;
  scheduled = window.setTimeout(drainQueue, delay);
}

function drainQueue() {
  scheduled = undefined;
  const record = queue.shift();
  if (!record) return;
  if (record.cancelled) {
    record.reject(new PreviewJobError("cancelled", "Preview was cancelled"));
    scheduleNext();
    return;
  }
  active = true;
  record.start().then(record.resolve, record.reject).finally(() => {
    active = false;
    scheduleNext();
  });
}

function withJobDeadline<T>(work: () => Promise<T>, timeoutMs: number, controller: AbortController): Promise<T> {
  return new Promise((resolve, reject) => {
    const onAbort = () => { cleanup(); reject(new PreviewJobError("cancelled", "Preview was cancelled")); };
    const timer = window.setTimeout(() => {
      reject(new PreviewJobError("timeout", "Preview generation timed out"));
      controller.abort();
    }, timeoutMs);
    controller.signal.addEventListener("abort", onAbort, {once:true});
    const cleanup = () => { window.clearTimeout(timer); controller.signal.removeEventListener("abort", onAbort); };
    if (controller.signal.aborted) { cleanup(); onAbort(); return; }
    work().then(resolve, reject).finally(cleanup);
  });
}

function runWorker(
  url: string,
  ext: string,
  width: number,
  height: number,
  limits: Limits,
  mode: PreviewMode,
  controller: AbortController,
  workerRef: { current: Worker | null },
) {
  return new Promise<WorkerResult>(async (resolve, reject) => {
    const id = crypto.randomUUID();
    let timer = 0;
    try {
      const buffer = await fetchPreviewBytes(url, limits.maxBytes, controller.signal);
      if (controller.signal.aborted) throw new PreviewJobError("cancelled", "Preview was cancelled");
      if (buffer.byteLength > limits.maxBytes) {
        throw new PreviewJobError("file_too_large", "Model exceeds the preview file-size budget", true);
      }
      const worker = new Worker(new URL("./previewWorker.ts", import.meta.url), { type: "module" });
      workerRef.current = worker;
      let onAbort = () => {};
      const cleanup = () => {
        window.clearTimeout(timer);
        controller.signal.removeEventListener("abort", onAbort);
        worker.terminate();
        workerRef.current = null;
      };
      onAbort = () => {
        cleanup();
        reject(new PreviewJobError("cancelled", "Preview was cancelled"));
      };
      controller.signal.addEventListener("abort", onAbort, { once: true });
      worker.onmessage = (event: MessageEvent<WorkerResult>) => {
        if (event.data.id !== id) return;
        cleanup();
        if (!event.data.ok) {
          const reason = event.data.reason || "invalid_geometry";
          const skipped = isPreviewLimit(reason);
          reject(new PreviewJobError(reason, event.data.detail || "Preview generation failed", skipped));
          return;
        }
        resolve(event.data);
      };
      worker.onerror = event => {
        cleanup();
        reject(new PreviewJobError("invalid_geometry", event.message || "Preview worker failed"));
      };
      timer = window.setTimeout(() => {
        cleanup();
        reject(new PreviewJobError("timeout", "Preview generation timed out"));
      }, limits.timeoutMs);
      worker.postMessage({ id, buffer, ext, width, height, limits, mode }, [buffer]);
    } catch (error) {
      if (controller.signal.aborted) {
        reject(new PreviewJobError("cancelled", "Preview was cancelled"));
      } else if (error instanceof RangeError) {
        reject(new PreviewJobError("file_too_large", "Model exceeds the preview file-size budget", true));
      } else {
        reject(error);
      }
    }
  });
}

// Keep geometry and rasterization in the worker. Encoding the small transferred
// image here avoids relying on a worker-owned Blob after termination in WebKit.
function thumbnailPng(image: ImageData): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = image.width;
  canvas.height = image.height;
  const context = canvas.getContext("2d");
  const error = new PreviewJobError("browser_unsupported", "Thumbnail encoding is unavailable");
  if (!context) throw error;
  context.putImageData(image, 0, 0);
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(error), "image/png");
  });
}

export type PreviewJobHandle<T> = { promise: Promise<T>; cancel: () => void };

// An old format/size decision may already tell us the first pass cannot
// succeed. Keep this separate from detail priority and never relax a cap for
// malformed input, timeouts, unsupported browsers or non-model previews.
function thumbnailPass(policy: PreviewPolicy, ext: string, size?: number, previous?: LimitReason) {
  const normal = limitsFor(policy, false);
  const larger = limitsFor(policy, true);
  const enabled = policy.deferred_model_previews && /^(stl|obj|3mf|step|stp)$/i.test(ext);
  if (previous && (!enabled || !(larger[limitKeys[previous]] > normal[limitKeys[previous]]))) {
    throw new PreviewJobError(previous, "No larger preview budget available", true);
  }
  const oversized = size !== undefined && size > normal.maxBytes && larger.maxBytes > normal.maxBytes;
  // Binary STL stores a fixed 84-byte header and exactly 50 bytes per facet.
  // Treat length as a scheduling hint only. The worker validates the file.
  const denseStl = ext.toLowerCase() === "stl" && size !== undefined &&
    (size - 84) % 50 === 0 && (size - 84) / 50 > normal.maxTriangles &&
    size <= larger.maxBytes && larger.maxTriangles > normal.maxTriangles;
  const deferred = !!enabled && (oversized || !!previous || denseStl);
  return { limits: deferred ? larger : normal, deferred };
}

export async function createPreviewJob<T extends PreviewMode>(options: {
  url: string;
  ext: string;
  width: number;
  height: number;
  mode: T;
  detail?: boolean;
  byteSize?: number;
  previousLimit?: LimitReason;
  onDeferred?: () => void;
  onStart?: () => void | Promise<void>;
}): Promise<PreviewJobHandle<PreviewResult<T>>> {
  const policy = await getPreviewPolicy();
  if (!options.detail && !policy.automatic_step_enabled && ["step", "stp"].includes(options.ext.toLowerCase())) {
    throw new PreviewJobError("step_manual_only", "STEP previews are detail-only", true);
  }
  const { limits: selectedLimits, deferred } = options.mode === "thumbnail" && !options.detail
    ? thumbnailPass(policy, options.ext, options.byteSize, options.previousLimit)
    : { limits: limitsFor(policy, Boolean(options.detail)), deferred: false };
  if (typeof options.byteSize === "number" && options.byteSize > selectedLimits.maxBytes) {
    throw new PreviewJobError(deferred ? "deferred_file_too_large" : "file_too_large",
      "Model exceeds the preview file-size budget", true);
  }
  if (deferred) options.onDeferred?.();
  const controller = new AbortController();
  const workerRef = { current: null as Worker | null };
  let record: JobRecord<unknown>;
  const promise = new Promise<unknown>((resolve, reject) => {
    record = {
      cancelled: false,
      priority: options.detail ? "interactive" : deferred ? "deferred" : "normal",
      bytes: options.byteSize ?? 0,
      resolve,
      reject,
      start: () => withJobDeadline(async () => {
        await options.onStart?.();
        const result = await runWorker(
          options.url,
          options.ext,
          options.width,
          options.height,
          selectedLimits,
          options.mode,
          controller,
          workerRef,
        );
        if (options.mode === "drawing") return new ImageData(result.pixels!, options.width, options.height);
        return options.mode === "thumbnail" ? thumbnailPng(result.image!) : result.geometry!;
      }, selectedLimits.timeoutMs, controller),
    };
    enqueue(record, policy.queue_limit);
  });
  return {
    promise: promise.catch(error => {
      if (deferred && error instanceof PreviewJobError && isPreviewLimit(error.reason)) {
        throw new PreviewJobError(`deferred_${error.reason}`, error.message, true);
      }
      throw error;
    }) as Promise<PreviewResult<T>>,
    cancel: () => {
      record!.cancelled = true;
      controller.abort();
      workerRef.current?.terminate();
      const index = queue.indexOf(record!);
      if (index >= 0) {
        queue.splice(index, 1);
        record!.reject(new PreviewJobError("cancelled", "Preview was cancelled"));
        scheduleNext();
      }
    },
  };
}

type LightBurnWorkerResult = {
  id: string;
  ok: boolean;
  blob?: Blob;
  reason?: PreviewReason;
  detail?: string;
};

function runLightBurnWorker(
  url: string,
  limits: Limits,
  controller: AbortController,
  workerRef: { current: Worker | null },
) {
  return new Promise<Blob>(async (resolve, reject) => {
    const id = crypto.randomUUID();
    let timer = 0;
    try {
      const buffer = await fetchPreviewBytes(url, limits.maxBytes, controller.signal);
      if (controller.signal.aborted) throw new PreviewJobError("cancelled", "Preview was cancelled");
      if (buffer.byteLength > limits.maxBytes) {
        throw new PreviewJobError("file_too_large", "LightBurn file exceeds the preview budget", true);
      }
      const worker = new Worker(new URL("./lightBurnPreviewWorker.ts", import.meta.url), { type: "module" });
      workerRef.current = worker;
      let onAbort = () => {};
      const cleanup = () => {
        window.clearTimeout(timer);
        controller.signal.removeEventListener("abort", onAbort);
        worker.terminate();
        workerRef.current = null;
      };
      onAbort = () => {
        cleanup();
        reject(new PreviewJobError("cancelled", "Preview was cancelled"));
      };
      controller.signal.addEventListener("abort", onAbort, { once: true });
      worker.onmessage = (event: MessageEvent<LightBurnWorkerResult>) => {
        if (event.data.id !== id) return;
        cleanup();
        if (!event.data.ok || !event.data.blob) {
          const reason = event.data.reason || "invalid_geometry";
          const skipped = ["archive_entries", "archive_expanded", "memory_budget"].includes(reason);
          reject(new PreviewJobError(reason, event.data.detail || "LightBurn preview generation failed", skipped));
          return;
        }
        resolve(event.data.blob);
      };
      worker.onerror = event => {
        cleanup();
        reject(new PreviewJobError("invalid_geometry", event.message || "LightBurn preview worker failed"));
      };
      timer = window.setTimeout(() => {
        cleanup();
        reject(new PreviewJobError("timeout", "LightBurn preview generation timed out"));
      }, limits.timeoutMs);
      worker.postMessage({ id, buffer, limits }, [buffer]);
    } catch (error) {
      if (controller.signal.aborted) reject(new PreviewJobError("cancelled", "Preview was cancelled"));
      else if (error instanceof RangeError) reject(new PreviewJobError("file_too_large", "LightBurn file exceeds the preview budget", true));
      else reject(error);
    }
  });
}

export async function createLightBurnPreviewJob(options: {
  url: string;
  byteSize?: number;
  onStart?: () => void | Promise<void>;
}): Promise<PreviewJobHandle<Blob>> {
  const policy = await getPreviewPolicy();
  const limits = limitsFor(policy, false);
  if (typeof options.byteSize === "number" && options.byteSize > limits.maxBytes) {
    throw new PreviewJobError("file_too_large", "LightBurn file exceeds the preview budget", true);
  }
  const controller = new AbortController();
  const workerRef = { current: null as Worker | null };
  let record: JobRecord<unknown>;
  const promise = new Promise<Blob>((resolve, reject) => {
    record = {
      cancelled: false,
      priority: "normal",
      bytes: options.byteSize ?? 0,
      resolve: value => resolve(value as Blob),
      reject,
      start: () => withJobDeadline(async () => {
        await options.onStart?.();
        return runLightBurnWorker(options.url, limits, controller, workerRef);
      }, limits.timeoutMs, controller),
    };
    enqueue(record, policy.queue_limit);
  });
  return {
    promise,
    cancel: () => {
      record!.cancelled = true;
      controller.abort();
      workerRef.current?.terminate();
      const index = queue.indexOf(record!);
      if (index >= 0) {
        queue.splice(index, 1);
        record!.reject(new PreviewJobError("cancelled", "Preview was cancelled"));
        scheduleNext();
      }
    },
  };
}
