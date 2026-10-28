import React from "react";
import { archivePrinterPreset, approvePresetImport, cancelPresetImport, commitPresetImport, createPresetImport, getPresetImport, listPrinterPresets, UnauthorizedError, type Machine } from "../lib/api";
import { useVaultCapabilities } from "../lib/CapabilityContext";
import { checkedPresetLaunch, parsePresetOverrides, PRESET_ADAPTERS, presetDimensions, type PresetAdapter, type PresetCandidate, type PresetGeometry, type PresetImport, type PrinterPreset } from "../lib/printerPresets";

type Props = { machine: Machine; onBack: () => void; onUnauthorized?: () => void };
type Draft = { selected: boolean; label: string; target: PrinterPreset | null; overrides: string; confirmed: boolean };
const button = "min-h-11 rounded-md border border-panel-strong px-3 py-2 text-sm disabled:opacity-50";
const input = "min-h-11 rounded-md border border-panel-strong bg-panel px-3 py-2 text-sm";

function Bed({ geometry }: { geometry: PresetGeometry }) {
  const bed = geometry.bed_polygon_mm;
  if (!bed?.length) return <p className="text-xs text-muted">Bed geometry is unknown.</p>;
  const width = Math.max(...bed.map(p => p.x)), depth = Math.max(...bed.map(p => p.y));
  const points = (vertices: { x: number; y: number }[]) => vertices.map(p => `${p.x},${depth - p.y}`).join(" ");
  return <svg role="img" aria-label="Bed shape and excluded regions; not print safety certification" viewBox={`-5 -5 ${width + 10} ${depth + 10}`} className="h-36 w-full max-w-64 rounded bg-panel">
    <polygon points={points(bed)} fill="#334155" stroke="#94a3b8" strokeWidth="1" vectorEffect="non-scaling-stroke" />
    {geometry.exclusion_polygons_mm?.map((polygon, index) => <polygon key={index} points={points(polygon)} fill="#b45309" fillOpacity="0.65" stroke="#fbbf24" strokeWidth="1" vectorEffect="non-scaling-stroke" />)}
  </svg>;
}
function CandidateDetails({ candidate }: { candidate: PresetCandidate }) {
  return <div className="space-y-2 text-sm">
    <p>{presetDimensions(candidate)}</p><Bed geometry={candidate} />
    <p className="text-xs text-muted">{candidate.source.kind} · {candidate.parser_version} · Application: {candidate.source.application_version || "not observed"} · Bundle: {candidate.source.bundle_version || "not observed"}</p>
    {candidate.reasons.length > 0 && <p className="text-xs text-amber-600 dark:text-amber-300">Review required: {candidate.reasons.join(", ")}</p>}
    <details><summary className="cursor-pointer">Exact imported layout and provenance</summary><pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded bg-panel p-2 text-xs">{JSON.stringify(candidate, null, 2)}</pre></details>
  </div>;
}

export default function PrinterPresetSettings({ machine, onBack, onUnauthorized }: Props) {
  const capabilities = useVaultCapabilities();
  const [presets, setPresets] = React.useState<PrinterPreset[]>([]);
  const [includeArchived, setIncludeArchived] = React.useState(false);
  const [more, setMore] = React.useState(false);
  const [adapter, setAdapter] = React.useState<PresetAdapter>("bambu");
  const [request, setRequest] = React.useState<PresetImport | null>(null);
  const [drafts, setDrafts] = React.useState<Draft[]>([]);
  const [matchingConfirmed, setMatchingConfirmed] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [message, setMessage] = React.useState("");
  const [now, setNow] = React.useState(Date.now());
  const launch = React.useRef<string | null>(null);
  const reviewDigest = React.useRef<string | null>(null);
  const mounted = React.useRef(true);
  const operationBusy = React.useRef(false);
  const activeMachine = !machine.archived_at && machine.category === "fdm_printer";
  const expired = !!request && !["committed", "cancelled"].includes(request.state) && now >= request.expires_at * 1000;
  const activeRequest = !!request && !expired && !["committed", "cancelled"].includes(request.state);
  const report = React.useCallback((error: unknown) => {
    if (error instanceof UnauthorizedError) { onUnauthorized?.(); return; }
    if (mounted.current) setMessage(error instanceof Error ? error.message : "Printer preset operation failed.");
  }, [onUnauthorized]);
  const applyStatus = React.useCallback((status: PresetImport) => {
    if (!mounted.current) return;
    setRequest(status); setNow(Date.now());
    if (status.state === "staged" && status.preview && status.preview_digest !== reviewDigest.current) {
      reviewDigest.current = status.preview_digest;
      setDrafts(status.preview.presets.map(candidate => ({ selected: false, label: candidate.source.name, target: null, overrides: "{}", confirmed: false })));
    }
  }, []);

  React.useEffect(() => { mounted.current = true; return () => { mounted.current = false; launch.current = null; }; }, []);
  const load = React.useCallback(async (append = false) => {
    const result = await listPrinterPresets(machine.id, includeArchived, append ? presets.length : 0);
    if (!mounted.current) return;
    setPresets(current => append ? [...current, ...result.items] : result.items); setMore(result.has_more);
  }, [machine.id, includeArchived, presets.length]);
  React.useEffect(() => { const controller = new AbortController();
    void listPrinterPresets(machine.id, includeArchived, 0, controller.signal).then(result => {
      if (!controller.signal.aborted) { setPresets(result.items); setMore(result.has_more); }
    }).catch(error => { if (!controller.signal.aborted) report(error); });
    return () => controller.abort();
  }, [machine.id, includeArchived, report]);

  React.useEffect(() => {
    if (!request || !activeRequest || !capabilities.importPresets || !["pending", "claimed", "approved"].includes(request.state)) return;
    const controller = new AbortController(); let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const status = await getPresetImport(request.id, controller.signal);
        if (controller.signal.aborted) return;
        applyStatus(status);
        if (["pending", "claimed", "approved"].includes(status.state) && Date.now() < status.expires_at * 1000) timer = setTimeout(poll, 1500);
      } catch (error) { if (!controller.signal.aborted) report(error); }
    };
    timer = setTimeout(poll, 500);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [request?.id, request?.state, activeRequest, capabilities.importPresets, report, applyStatus]);
  React.useEffect(() => { if (!request) return; const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, [request?.id]);
  React.useEffect(() => { if (!capabilities.importPresets) { launch.current = null; setRequest(null); setDrafts([]); } }, [capabilities.importPresets]);
  React.useEffect(() => { setMatchingConfirmed(false); }, [request?.id, request?.matching_code]);

  const operation = async (work: () => Promise<void>) => {
    if (operationBusy.current) return; operationBusy.current = true; setBusy(true); setMessage("");
    try { await work(); } catch (error) { report(error); } finally { operationBusy.current = false; if (mounted.current) setBusy(false); }
  };
  const start = () => operation(async () => {
    if (!capabilities.importPresets || !activeMachine || activeRequest) return;
    if (window.location.protocol !== "https:") throw new Error("Printer preset import requires HTTPS. Saved presets remain usable without the bridge.");
    const created = await createPresetImport(adapter);
    if (!mounted.current) return;
    launch.current = checkedPresetLaunch(created, window.location.origin);
    const { launch_url: _secretURL, ...status } = created;
    setRequest(status); setDrafts([]); setMatchingConfirmed(false); reviewDigest.current = null; setNow(Date.now());
  });
  const patch = (index: number, update: Partial<Draft>) => setDrafts(current => current.map((draft, i) => i === index ? { ...draft, ...update } : draft));
  const save = () => operation(async () => {
    if (!capabilities.importPresets || !activeMachine || !request?.preview_digest || request.state !== "staged" || expired) return;
    const selections = drafts.flatMap((draft, index) => {
      if (!draft.selected) return [];
      const overrides = parsePresetOverrides(draft.overrides);
      if (Object.keys(overrides).length && !draft.confirmed) throw new Error("Confirm the separate layout overrides for every selected preset.");
      return [{ index, machine_id: machine.id, label: draft.label.trim(), preset_id: draft.target?.id ?? null, expected_version: draft.target?.current_version ?? null, overrides }];
    });
    if (!selections.length) throw new Error("Select at least one reviewed preset.");
    await commitPresetImport(request.id, request.preview_digest, selections);
    launch.current = null; setRequest(await getPresetImport(request.id)); await load(); setMessage("Printer presets saved. Existing snapshots were not rewritten.");
  });

  return <div className="space-y-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-xl font-semibold">Printer presets · {machine.name}</h2><p className="text-sm text-muted">Saved layout geometry, not printer discovery or control.</p></div><button className={button} onClick={onBack}>Back to Machines</button></header>
    <p className="rounded-lg border border-panel bg-panel-soft p-4 text-sm">Saved presets work while the workstation bridge is offline. Import and refresh run only when requested on a Windows or Linux slicer workstation. New Mac preset import is unavailable in v5.1; other Mac workflows are unchanged.</p>
    {message && <p role="status" className="rounded border border-amber-500/40 p-3 text-sm">{message}</p>}
    {capabilities.importPresets && activeMachine && <section className="space-y-3 rounded-lg border border-panel bg-panel-soft p-4">
      <h3 className="font-semibold">Import or refresh printer presets</h3>
      {!activeRequest && <div className="flex flex-wrap gap-2"><label className="flex items-center gap-2 text-sm">Slicer<select aria-label="Slicer" className={input} value={adapter} disabled={busy} onChange={e => setAdapter(e.target.value as PresetAdapter)}>{PRESET_ADAPTERS.map(a => <option key={a.id} value={a.id}>{a.label}</option>)}</select></label><button className={button} disabled={busy} onClick={() => void start()}>Start preset import</button></div>}
      {request && <div className="space-y-3">
        <p className="text-sm">{PRESET_ADAPTERS.find(a => a.id === request.adapter_id)?.label} · {expired ? "Expired — start a new import" : request.state} · Destination: {machine.name}</p>
        {activeRequest && request.state === "pending" && <><p className="text-sm">Use the matched v5.1 bridge on this workstation. Opening the bridge does not grant profile-reading or sharing consent; its local page asks separately.</p><button className={button} disabled={!launch.current || busy} onClick={() => { if (launch.current) window.location.assign(launch.current); }}>Open bridge for this request</button></>}
        {activeRequest && request.state === "claimed" && <><p className="break-all text-sm">Vault: {request.origin}</p><p className="font-mono text-lg" aria-label="Matching code">{request.matching_code}</p><label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={matchingConfirmed} onChange={e => setMatchingConfirmed(e.target.checked)} />The code, vault address and slicer match the bridge page on my workstation.</label><button className={button} disabled={busy || !matchingConfirmed || !request.matching_code} onClick={() => void operation(async () => { setRequest(await approvePresetImport(request.id, request.matching_code!)); })}>Approve this workstation request</button></>}
        {activeRequest && request.state === "approved" && <p className="text-sm">Return to the bridge page, check approval, select your source and review the exact metadata before sending it here.</p>}
        {activeRequest && request.state === "staged" && request.preview && <div className="space-y-3">
          <p className="text-sm">Review the received metadata. Choose new presets or explicit refresh targets; no Machine is created automatically. Dimensions are layout constraints, not print-safety certification.</p>
          {request.preview.presets.map((candidate, index) => { const draft = drafts[index]; if (!draft) return null; const unsupported = candidate.technology !== "fdm" || candidate.reasons.some(r => r.startsWith("unsupported_")); return <article key={index} className="space-y-3 rounded-lg border border-panel-strong bg-panel p-3">
            <label className="flex items-start gap-2 font-medium"><input type="checkbox" disabled={unsupported || busy} checked={draft.selected} onChange={e => patch(index, { selected: e.target.checked })} />{candidate.source.name}{unsupported && <span className="text-xs text-amber-600">Unsupported printer/tool semantics</span>}</label>
            <CandidateDetails candidate={candidate} />
            <div className="grid gap-2 sm:grid-cols-2"><label className="flex flex-col gap-1 text-sm">Save as<select aria-label="Save as" className={input} value={draft.target?.id || ""} disabled={busy} onChange={e => { const target = presets.find(p => p.id === e.target.value) ?? null; patch(index, { target, label: target?.label ?? candidate.source.name, overrides: JSON.stringify(target?.snapshot.content.overrides || {}, null, 2), confirmed: false }); }}><option value="">New preset</option>{presets.filter(p => !p.archived_at && p.machine_available && p.snapshot.content.imported.adapter_id === request.adapter_id).map(p => <option key={p.id} value={p.id}>Refresh {p.label} · v{p.current_version}</option>)}</select></label><label className="flex flex-col gap-1 text-sm">Preset label<input className={input} maxLength={200} value={draft.label} disabled={busy} onChange={e => patch(index, { label: e.target.value })} /></label></div>
            {draft.target && <details><summary>Compare with saved version {draft.target.current_version}</summary><CandidateDetails candidate={draft.target.snapshot.content.imported} /><p className="text-xs">Refresh creates a new snapshot; existing recipes retain the old one.</p></details>}
            <details><summary className="cursor-pointer text-sm">Separate layout overrides</summary><p className="my-2 text-xs text-muted">Optional typed geometry only: bed_polygon_mm, exclusion_polygons_mm, max_height_mm, nozzle_diameter_mm, source_origin_mm. Points use {"{\"x\":0,\"y\":0}"}; units are millimetres. Leave {"{}"} to keep imported values. The server validates polygon shape and completeness before saving.</p><textarea aria-label={`Layout overrides for ${candidate.source.name}`} className={`${input} w-full font-mono text-xs`} rows={6} maxLength={100000} value={draft.overrides} disabled={busy} onChange={e => patch(index, { overrides: e.target.value, confirmed: false })} /></details>
            {draft.overrides.trim() !== "{}" && <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={draft.confirmed} disabled={busy} onChange={e => patch(index, { confirmed: e.target.checked })} />I reviewed these separate overrides against the newly imported geometry.</label>}
          </article>; })}
          <button className={`${button} bg-accent`} disabled={busy || !drafts.some(d => d.selected) || drafts.some(d => d.selected && !d.label.trim())} onClick={() => void save()}>Save selected presets to {machine.name}</button>
        </div>}
        {activeRequest && <div className="flex flex-wrap gap-2"><button className={button} disabled={busy} onClick={() => void operation(async () => { applyStatus(await getPresetImport(request.id)); })}>Refresh request status</button><button className={button} disabled={busy} onClick={() => void operation(async () => { await cancelPresetImport(request.id); launch.current = null; setRequest(current => current ? { ...current, state: "cancelled" } : null); setDrafts([]); })}>Cancel import</button></div>}
      </div>}
    </section>}
    <section className="space-y-3 rounded-lg border border-panel bg-panel-soft p-4"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Saved presets</h3><label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={busy} checked={includeArchived} onChange={e => setIncludeArchived(e.target.checked)} />Include archived</label></div>
      {!presets.length && <p className="text-sm text-muted">No saved presets in this view.</p>}
      {presets.map(preset => <article key={preset.id} className="space-y-2 rounded border border-panel-strong bg-panel p-3"><div className="flex flex-wrap justify-between gap-2"><h4 className="font-medium">{preset.label} · v{preset.current_version}{preset.archived_at && " · Archived"}</h4>{capabilities.manageContent && <button className={button} disabled={busy || (!!preset.archived_at && !activeMachine)} onClick={() => void operation(async () => { await archivePrinterPreset(preset.id, !preset.archived_at); await load(); })}>{preset.archived_at ? "Restore" : "Archive"}</button>}</div><p className="text-sm">{presetDimensions(preset.snapshot.content.effective)}</p><Bed geometry={preset.snapshot.content.effective} />{!preset.machine_available && <p className="text-xs text-amber-600">Machine unavailable for new associations; saved snapshot retained.</p>}<details><summary className="text-sm">Snapshot, source and overrides</summary><pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(preset.snapshot.content, null, 2)}</pre></details></article>)}
      {more && <button className={button} disabled={busy} onClick={() => void operation(() => load(true))}>Load more presets</button>}
    </section>
  </div>;
}
