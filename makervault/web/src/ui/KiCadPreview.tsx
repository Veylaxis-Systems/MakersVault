import React, { useEffect, useRef, useState } from "react";
import { CircuitBoard, ZoomIn, ZoomOut } from "lucide-react";
import { fileUrl, updatePreviewState, uploadGeneratedThumbnail, type Asset } from "../lib/api";
import { drawingExtension, drawingLabels, summaryExtensions } from "../lib/kiCadFormats";
import {
  createPreviewJob,
  PreviewJobError,
  PreviewQueueFullError,
  PREVIEW_RETRY_MS,
  type PreviewJobHandle,
} from "../lib/previewJobs";
import type { PreviewMode } from "../lib/settings";

const archiveMime = "application/vnd.kicad.project+zip";
export function isKiCadArchive(file: Pick<Asset, "filename" | "mime">) {
  return file.mime === archiveMime && file.filename.toLowerCase().endsWith(".zip");
}

export function kiCadLabel(asset: Asset) {
  if (isKiCadArchive(asset)) return "KiCad project";
  return drawingLabels[drawingExtension(asset.filename)] || null;
}

type Index = { project: string; files: number; drawings: string[] };
type Props = {
  asset: Asset;
  detail: boolean;
  mode: PreviewMode;
  onAssetChanged?: (asset: Asset) => void;
};

export default function KiCadPreview({ asset, detail, mode, onAssetChanged }: Props) {
  const archive = isKiCadArchive(asset);
  const revision = asset.current_revision_id;
  const base = fileUrl(`/asset/${asset.id}/revisions/${revision}`);
  const projectUrl = base + "/kicad";
  const ext = archive ? "kicad" : drawingExtension(asset.filename);
  const summary = summaryExtensions.has(ext);
  const [index, setIndex] = useState<Index | null>(null);
  const [drawing, setDrawing] = useState(0);
  const [back, setBack] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [visible, setVisible] = useState(detail);
  const [requested, setRequested] = useState(detail);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [rendered, setRendered] = useState("");
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const cached = !detail && asset.thumb_url ? fileUrl(asset.thumb_url) : "";
  const drawingUrl = archive
    ? projectUrl + "?drawing=" + drawing + "&detail=" + detail
    : revision
      ? base + "/file"
      : fileUrl(asset.url);
  const target = drawingUrl + (back ? "#back" : "#front");
  const drawn = rendered === target;
  const currentName = index?.drawings[drawing] || asset.filename;
  const board = /\.kicad_pcb$/i.test(currentName);
  const auto =
    mode === "automatic" && asset.preview_status !== "skipped_policy" && asset.preview_status !== "failed";
  const enabled = !cached && (detail || (mode !== "disabled" && (requested || (auto && visible))));

  useEffect(() => {
    if (!detail || !archive) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      controller.abort();
      setError("Project index timed out.");
    }, 15000);
    fetch(projectUrl, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (!controller.signal.aborted) setIndex(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Couldn’t load the project index.");
      })
      .finally(() => window.clearTimeout(timer));
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [archive, detail, projectUrl, attempt]);

  useEffect(() => {
    if (detail || !auto || cached || !panel.current) return;
    if (typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    });
    observer.observe(panel.current);
    return () => observer.disconnect();
  }, [auto, cached, detail]);

  useEffect(() => {
    if (!enabled) return;
    let disposed = false,
      timer = 0;
    let job: PreviewJobHandle<ImageData> | undefined;
    setError("");
    setRendered("");
    const render = async () => {
      try {
        job = await createPreviewJob({
          url: drawingUrl,
          ext: back ? "kicad-back" : ext,
          mode: "drawing",
          width: detail ? (summary ? 1440 : 2400) : 512,
          height: detail ? (summary ? 900 : 1800) : 320,
          detail,
          byteSize: archive ? undefined : asset.size,
        });
        if (disposed) job.cancel();
        const pixels = await job.promise;
        if (disposed) return;
        const canvas = canvasRef.current;
        const ctx = canvas?.getContext("2d");
        if (!canvas || !ctx) throw new Error("Drawing canvas unavailable");
        canvas.width = pixels.width;
        canvas.height = pixels.height;
        ctx.putImageData(pixels, 0, 0);
        setRendered(target);
        if (!detail && onAssetChanged && revision) {
          try {
            const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve));
            if (disposed || !blob) return;
            const updated = await uploadGeneratedThumbnail(asset.id, blob, revision);
            if (!disposed) onAssetChanged(updated);
          } catch {
            /* The local preview stays available if persistence fails. */
          }
        }
      } catch (err) {
        if (disposed) return;
        if (err instanceof PreviewQueueFullError) {
          timer = window.setTimeout(render, PREVIEW_RETRY_MS);
          return;
        }
        const limited = err instanceof PreviewJobError && err.skipped;
        setError(limited ? "File exceeds preview limits." : "Couldn’t preview this file.");
        if (
          !detail &&
          onAssetChanged &&
          revision &&
          err instanceof PreviewJobError &&
          !["cancelled", "browser_unsupported"].includes(err.reason)
        ) {
          try {
            const updated = await updatePreviewState(asset.id, {
              revision_id: revision,
              status: limited ? "skipped_policy" : "failed",
              reason: err.reason,
            });
            if (!disposed) onAssetChanged(updated);
          } catch {
            /* Preserve the local fallback if the revision changed. */
          }
        }
      }
    };
    void render();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
      job?.cancel();
    };
  }, [
    enabled,
    asset.id,
    asset.size,
    revision,
    archive,
    ext,
    drawingUrl,
    back,
    attempt,
    detail,
    onAssetChanged,
    target,
  ]);

  const button =
    "rounded border border-panel-strong bg-panel-soft px-2 py-1 text-xs hover:bg-panel-strong disabled:opacity-50";
  const alt = `KiCad preview of ${currentName}`;
  return (
    <div ref={panel} className="flex h-full w-full flex-col items-center justify-center gap-2 text-xs">
      {detail && !summary && (
        <div className="flex w-full flex-wrap items-center gap-2 px-2 pt-2">
          {index && (
            <>
              <select
                aria-label="KiCad drawing"
                className="min-w-0 max-w-full flex-1 rounded border border-panel-strong bg-panel-soft p-1.5"
                value={drawing}
                onChange={(e) => {
                  setBack(false);
                  setZoom(1);
                  setDrawing(Number(e.target.value));
                }}
              >
                {index.drawings.map((name, i) => (
                  <option key={name} value={i}>
                    {/\.kicad_pcb$/i.test(name) ? "PCB" : "Schematic"} · {name}
                  </option>
                ))}
              </select>
              <span className="text-muted">{index.files} files</span>
            </>
          )}
          {board &&
            ["Front", "Back"].map((name, i) => (
              <button
                type="button"
                key={name}
                className={button + " aria-pressed:bg-accent"}
                aria-pressed={back === Boolean(i)}
                onClick={() => setBack(Boolean(i))}
              >
                {name}
              </button>
            ))}
          <button
            type="button"
            aria-label="Zoom out"
            className={button}
            disabled={zoom === 1}
            onClick={() => setZoom((v) => v - 1)}
          >
            <ZoomOut size={16} />
          </button>
          <button
            type="button"
            aria-label="Zoom in"
            className={button}
            disabled={zoom === 4}
            onClick={() => setZoom((v) => v + 1)}
          >
            <ZoomIn size={16} />
          </button>
        </div>
      )}
      {cached ? (
        <img className="h-full w-full object-contain" alt={alt} src={cached} />
      ) : (
        <div hidden={!drawn} className="min-h-0 w-full flex-1 overflow-auto">
          <canvas
            ref={canvasRef}
            className="max-w-none object-contain"
            role="img"
            aria-label={alt}
            style={{ width: zoom * 100 + "%", height: zoom * 100 + "%" }}
          />
        </div>
      )}
      {detail && drawn && error && (
        <button type="button" className={button} onClick={() => setAttempt((v) => v + 1)}>
          {error} Retry
        </button>
      )}
      {!cached && !drawn && (
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-2 p-2 text-center text-muted">
          <CircuitBoard size={30} aria-hidden="true" />
          {mode === "disabled" && !detail ? (
            "Preview generation disabled"
          ) : error || (!requested && asset.preview_status === "failed") ? (
            <>
              <span role="status">{error || "Couldn’t preview this file."}</span>
              <button
                type="button"
                className={button}
                onClick={() => {
                  setRequested(true);
                  setAttempt((v) => v + 1);
                }}
              >
                Retry preview
              </button>
            </>
          ) : enabled ? (
            <span role="status">{summary ? "Reading file…" : "Drawing preview…"}</span>
          ) : (
            <button type="button" className={button} onClick={() => setRequested(true)}>
              {summary ? "Show summary" : "Preview drawing"}
            </button>
          )}
        </div>
      )}
      {detail && (
        <div className="max-w-full truncate px-3 pb-2 text-muted">
          {index && index.project + " · "}
          {summary ? "File summary" : "Layout overview"} · Verify details in KiCad
        </div>
      )}
    </div>
  );
}
