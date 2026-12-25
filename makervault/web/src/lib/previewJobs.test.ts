import { afterEach, beforeEach, expect, it, vi } from "vitest";
vi.mock("./api", () => ({ getPreviewPolicy: vi.fn() }));
import { getPreviewPolicy, type PreviewPolicy } from "./api";
import { createPreviewJob, PreviewQueueFullError, type LimitReason } from "./previewJobs";
const options = { url: "/model", ext: "stl", width: 120, height: 120, mode: "geometry" as const };
beforeEach(() => {
  vi.stubGlobal("window", globalThis);
  vi.mocked(getPreviewPolicy).mockResolvedValue({
    queue_limit: 8,
    automatic_max_bytes: 1024,
    automatic_max_triangles: 100,
    automatic_memory_bytes: 1024,
    automatic_timeout_seconds: 0.02,
  } as PreviewPolicy);
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise(() => {})),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("leaves STEP cards paused on servers with detail-only conversion", async () => {
  await expect(createPreviewJob({ ...options, ext: "STEP", mode: "thumbnail" })).rejects.toMatchObject({
    reason: "step_manual_only",
  });
  expect(fetch).not.toHaveBeenCalled();
});
it("checks the automatic size limit before downloading a STEP card", async () => {
  const policy = await getPreviewPolicy();
  vi.mocked(getPreviewPolicy).mockResolvedValue({ ...policy, automatic_step_enabled: true });
  await expect(
    createPreviewJob({ ...options, ext: "stp", byteSize: 1025, mode: "thumbnail" }),
  ).rejects.toMatchObject({ reason: "file_too_large" });
  expect(fetch).not.toHaveBeenCalled();
});
it("times out a stalled download and allows the next queued job to start", async () => {
  const first = await createPreviewJob(options),
    firstResult = first.promise.catch((error) => error);
  const second = await createPreviewJob(options),
    secondResult = second.promise.catch((error) => error);
  expect((await firstResult).reason).toBe("timeout");
  expect((await secondResult).reason).toBe("timeout");
  expect(fetch).toHaveBeenCalledTimes(2);
});
it("cancels a stalled download immediately and releases the queue", async () => {
  const first = await createPreviewJob(options),
    result = first.promise.catch((error) => error);
  first.cancel();
  expect((await result).reason).toBe("cancelled");
  const second = await createPreviewJob(options),
    next = second.promise.catch((error) => error);
  expect((await next).reason).toBe("timeout");
});
it("includes a stalled state update in the deadline without starting a download", async () => {
  const first = await createPreviewJob({ ...options, onStart: () => new Promise(() => {}) });
  await expect(first.promise).rejects.toMatchObject({ reason: "timeout" });
  expect(fetch).not.toHaveBeenCalled();
});

async function enableSecondPass(queue_limit = 8) {
  vi.mocked(getPreviewPolicy).mockResolvedValue({
    ...(await getPreviewPolicy()),
    queue_limit,
    deferred_model_previews: true,
    automatic_3mf_entries: 16,
    automatic_3mf_expanded_bytes: 4096,
    detail_3mf_entries: 32,
    detail_3mf_expanded_bytes: 8192,
    detail_max_bytes: 4096,
    detail_max_triangles: 400,
    detail_memory_bytes: 2048,
    detail_timeout_seconds: 1,
  });
}

it("orders a batch by detail, smaller cards, then deferred models without starting two jobs", async () => {
  await enableSecondPass();
  const order: string[] = [];
  let running = 0,
    peak = 0;
  const batch = [
    { url: "paused", byteSize: 100, previousLimit: "too_many_triangles" as const },
    { url: "large", byteSize: 2050 },
    { url: "normal", byteSize: 500 },
    { url: "small", byteSize: 200 },
    { url: "detail", byteSize: 2048, detail: true },
  ];
  const jobs = await Promise.all(
    batch.map((item) =>
      createPreviewJob({
        ...options,
        ...item,
        mode: item.detail ? "geometry" : "thumbnail",
        onStart: async () => {
          order.push(item.url);
          peak = Math.max(peak, ++running);
          await new Promise((resolve) => setTimeout(resolve, 1));
          running--;
          throw new Error("stop after admission");
        },
      }),
    ),
  );
  await Promise.allSettled(jobs.map((j) => j.promise));
  expect(peak).toBe(1);
  expect(order).toEqual(["detail", "small", "normal", "paused", "large"]);
  expect(fetch).not.toHaveBeenCalled();
});

it("makes room for foreground work when all slots are occupied by deferred cards", async () => {
  await enableSecondPass(1);
  const waiting = await createPreviewJob({ ...options, mode: "thumbnail", byteSize: 1900 });
  const displaced = waiting.promise.catch((e) => e);
  const small = await createPreviewJob({ ...options, mode: "thumbnail", byteSize: 12 });
  const overflow = small.promise.catch((e) => e);
  const detail = await createPreviewJob({ ...options, detail: true });
  const cancelled = detail.promise.catch((e) => e);
  detail.cancel();
  expect(await displaced).toBeInstanceOf(PreviewQueueFullError);
  expect(await overflow).toBeInstanceOf(PreviewQueueFullError);
  expect((await cancelled).reason).toBe("cancelled");
  expect(fetch).not.toHaveBeenCalled();
});

it.each<LimitReason>([
  "file_too_large",
  "too_many_triangles",
  "memory_budget",
  "archive_entries",
  "archive_expanded",
])("defers an existing %s skip and cancels cleanly while waiting", async (previousLimit) => {
  await enableSecondPass();
  const onDeferred = vi.fn();
  const job = await createPreviewJob({
    ...options,
    ext: "3mf",
    mode: "thumbnail",
    previousLimit,
    onDeferred,
  });
  expect(onDeferred).toHaveBeenCalledOnce();
  job.cancel();
  await expect(job.promise).rejects.toMatchObject({ reason: "cancelled" });
  expect(fetch).not.toHaveBeenCalled();
});
it("enforces the final cap before download and preserves interactive and drawing limits", async () => {
  await enableSecondPass();
  await expect(createPreviewJob({ ...options, mode: "thumbnail", byteSize: 4097 })).rejects.toMatchObject({
    reason: "deferred_file_too_large",
    skipped: true,
  });
  await expect(
    createPreviewJob({ ...options, mode: "drawing", ext: "gbr", byteSize: 1025 }),
  ).rejects.toMatchObject({ reason: "file_too_large" });
  await expect(createPreviewJob({ ...options, detail: true, byteSize: 4097 })).rejects.toMatchObject({
    reason: "file_too_large",
  });
  expect(fetch).not.toHaveBeenCalled();
});
it("does not repeat an automatic skip with the same limits or when disabled", async () => {
  await enableSecondPass();
  for (const override of [{ detail_max_triangles: 100 }, { deferred_model_previews: false }]) {
    await enableSecondPass();
    vi.mocked(getPreviewPolicy).mockResolvedValue({ ...(await getPreviewPolicy()), ...override });
    await expect(
      createPreviewJob({ ...options, mode: "thumbnail", previousLimit: "too_many_triangles" }),
    ).rejects.toMatchObject({ reason: "too_many_triangles" });
  }
  expect(fetch).not.toHaveBeenCalled();
});
