import React from "react";
import { UnauthorizedError, type Asset, type ArtifactRevision } from "../lib/api";
import { useVaultCapabilities } from "../lib/CapabilityContext";
import * as api from "../lib/plateApi";
import { dimensions, instanceBounds, newInstanceId, newInstances, placeInstance, plateInput, plateReason,
  type PlateDetail, type PlateInstance, type PlateRecipe, type PlateSource, type PlateVerdict, type PlateVersion, type SourceStatus, type Units } from "../lib/plates";
import { presetDimensions, type PrinterPreset } from "../lib/printerPresets";
import PlateCanvas from "./PlateCanvas";
import { plateAdapters, type PlateAdapter } from "../lib/plateHandoff";

const button = "min-h-11 rounded-md border border-panel-strong px-3 py-2 text-sm disabled:opacity-50";
const input = "min-h-11 min-w-0 rounded-md border border-panel-strong bg-panel px-3 py-2 text-sm";
const format = (value: number) => Number(value.toFixed(3)).toLocaleString();
type Props = { projectId: string; onUnauthorized?: () => void };
type Review = { source: PlateSource; units: Units; quantity: number; confirmed: boolean; replaceId?: string };

function NumberField({ label, value, onChange, disabled, min, max }: { label: string; value: number; onChange: (v: number) => void; disabled: boolean; min?: number; max?: number }) {
  const [text, setText] = React.useState(String(value));
  React.useEffect(() => setText(String(Number(value.toFixed(6)))), [value]);
  const commit = () => {
    const number = Number(text);
    if (!text.trim() || !Number.isFinite(number) || (min !== undefined && number < min) || (max !== undefined && number > max)) { setText(String(value)); return; }
    onChange(number);
  };
  return <label className="flex min-w-0 flex-col gap-1 text-sm">{label}<input className={input} type="number" step="any" min={min} max={max} disabled={disabled}
    value={text} onChange={event => setText(event.target.value)} onBlur={commit} onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); commit(); } }} /></label>;
}

export default function ProjectPlates({ projectId, onUnauthorized }: Props) {
  const capabilities = useVaultCapabilities();
  const [recipes, setRecipes] = React.useState<PlateRecipe[]>([]), [archived, setArchived] = React.useState(false), [more, setMore] = React.useState(false);
  const [editing, setEditing] = React.useState(false), [detail, setDetail] = React.useState<PlateDetail | null>(null);
  const [name, setName] = React.useState("New plate"), [instances, setInstances] = React.useState<PlateInstance[]>([]);
  const [presets, setPresets] = React.useState<PrinterPreset[]>([]), [morePresets, setMorePresets] = React.useState(false), [target, setTarget] = React.useState("");
  const [spacing, setSpacing] = React.useState(2), [clearance, setClearance] = React.useState(1), [selected, setSelected] = React.useState<string | null>(null);
  const [verdict, setVerdict] = React.useState<PlateVerdict | null>(null), [checked, setChecked] = React.useState(false), [dirty, setDirty] = React.useState(false);
  const [statuses, setStatuses] = React.useState<SourceStatus[]>([]), [warnings, setWarnings] = React.useState<string[]>([]);
  const [versions, setVersions] = React.useState<PlateVersion[]>([]), [moreVersions, setMoreVersions] = React.useState(false);
  const [picker, setPicker] = React.useState(false), [query, setQuery] = React.useState(""), [candidates, setCandidates] = React.useState<Asset[]>([]), [moreCandidates, setMoreCandidates] = React.useState(false);
  const [sourceAsset, setSourceAsset] = React.useState<Asset | null>(null), [revisions, setRevisions] = React.useState<ArtifactRevision[]>([]), [review, setReview] = React.useState<Review | null>(null);
  const [busy, setBusy] = React.useState(""), [message, setMessage] = React.useState(""), [confirmation, setConfirmation] = React.useState("");
  const [slicer, setSlicer] = React.useState<PlateAdapter | "">("");
  const [handoff, setHandoff] = React.useState<{ url: string; expiresAt: number } | null>(null);
  const active = React.useRef<AbortController | null>(null), alive = React.useRef(true);
  const previousManage = React.useRef(capabilities.manageContent);
  const heading = React.useRef<HTMLHeadingElement>(null), entry = React.useRef<HTMLButtonElement>(null);
  React.useEffect(() => { alive.current = true; return () => { alive.current = false; active.current?.abort(); }; }, []);
  React.useEffect(() => {
    if (!handoff) return;
    const timer = window.setTimeout(() => setHandoff(null), Math.max(0, handoff.expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [handoff]);
  React.useEffect(() => { setHandoff(null); }, [dirty, slicer, detail, editing, capabilities.createHandoff]);
  const run = async (label: string, work: (signal: AbortSignal) => Promise<void>) => {
    if (active.current) return;
    const controller = new AbortController(); active.current = controller; setBusy(label); setMessage("");
    try { await work(controller.signal); }
    catch (error) {
      if (!alive.current) return;
      if (error instanceof UnauthorizedError) onUnauthorized?.();
      else setMessage(controller.signal.aborted ? (label === "Saving" ? "Request cancelled. A save may already have completed; reload the recipe list/history before retrying." : "Operation cancelled.") : error instanceof Error ? error.message : "Plate operation failed.");
    } finally { if (active.current === controller) { active.current = null; if (alive.current) setBusy(""); } }
  };
  const loadRecipes = async (signal: AbortSignal, append = false) => {
    const result = await api.listPlates(projectId, archived, append ? recipes.length : 0, signal);
    if (signal.aborted || !alive.current) return;
    setRecipes(current => append ? [...current, ...result.items] : result.items); setMore(result.items.length === 100);
  };
  React.useEffect(() => {
    const controller = new AbortController(); active.current = controller; setBusy("Loading plates");
    void loadRecipes(controller.signal).catch(error => {
      if (!controller.signal.aborted && alive.current) {
        if (error instanceof UnauthorizedError) onUnauthorized?.();
        else setMessage(error instanceof Error ? error.message : "Unable to load plates.");
      }
    }).finally(() => { if (active.current === controller) { active.current = null; if (alive.current) setBusy(""); } });
    return () => { controller.abort(); if (active.current === controller) active.current = null; };
  }, [projectId, archived]);
  React.useEffect(() => {
    if (!capabilities.manageContent && previousManage.current) { active.current?.abort(); setReview(null); setPicker(false); }
    previousManage.current = capabilities.manageContent;
  }, [capabilities.manageContent]);
  const loadPresets = async (signal: AbortSignal, append = false) => {
    const result = await api.platePresets(append ? presets.length : 0, signal);
    if (signal.aborted || !alive.current) return;
    setPresets(current => append ? [...current, ...result.items] : result.items); setMorePresets(result.has_more);
  };
  const apply = (value: PlateDetail) => {
    setDetail(value); setName(value.name); setInstances(value.version.content.instances); setTarget(""); setSpacing(value.version.content.spacing_mm); setClearance(value.version.content.clearance_mm);
    setVerdict(value.version.content.validation); setChecked(false); setDirty(false); setStatuses(value.source_status); setWarnings(value.target_warnings);
    setSelected(value.version.content.instances[0]?.id || null); setPicker(false); setReview(null); setConfirmation("");
  };
  const mayDiscard = () => !dirty || window.confirm("Discard unsaved plate changes?");
  const open = (recipeId?: string, version?: number) => {
    if (!mayDiscard()) return;
    void run("Opening plate", async signal => {
      if (recipeId) {
        const [value, history] = await Promise.all([api.getPlate(recipeId, version, signal), api.plateVersions(recipeId, 0, signal)]);
        if (signal.aborted || !alive.current) return;
        apply(value); setVersions(history.items); setMoreVersions(history.items.length === 100);
      } else {
        setDetail(null); setName("New plate"); setInstances([]); setSelected(null); setTarget(""); setSpacing(2); setClearance(1);
        setVerdict(null); setChecked(false); setDirty(false); setStatuses([]); setWarnings([]); setVersions([]); setMoreVersions(false); setPicker(false); setReview(null);
      }
      await loadPresets(signal);
      if (signal.aborted || !alive.current) return;
      setEditing(true); requestAnimationFrame(() => heading.current?.focus());
    });
  };
  const invalidate = () => {
    setVerdict(null); setChecked(false); setDirty(true); setMessage("");
    setStatuses(current => current.map(status => status.state === "verified" ? { ...status, state: "requires_byte_check" } : status));
  };
  const changeInstance = (value: PlateInstance) => { setInstances(current => current.map(item => item.id === value.id ? value : item)); invalidate(); };
  const chosen = presets.find(p => p.id === target);
  const geometry = chosen?.snapshot.content.effective || (!target ? detail?.version.content.preset.content.effective : undefined);
  const selectedInstance = instances.find(value => value.id === selected), selectedBounds = selectedInstance && instanceBounds(selectedInstance);
  const readOnly = !capabilities.manageContent || !!detail?.archived_at, disabled = !!busy || readOnly;
  const exportUnavailable = !!busy || dirty || !detail || !!detail.archived_at || !detail.version.content.validation.valid
    || statuses.some(s => !["verified", "requires_byte_check"].includes(s.state)) || warnings.some(w => w.endsWith("_deleted"));
  const inputBody = () => plateInput(detail?.version.id || null, chosen ? { id: chosen.id, version: chosen.current_version } : null, spacing, clearance, instances);
  const layout = (operation: "arrange" | "validate") => void run(operation === "arrange" ? "Arranging" : "Validating", async signal => {
    const result = await api.planPlate(projectId, detail?.id || null, inputBody(), operation, signal);
    if (signal.aborted || !alive.current) return;
    setInstances(result.content.instances); setVerdict(result.content.validation); setChecked(true); setStatuses(result.source_status); setWarnings(result.target_warnings);
    if (operation === "arrange") setDirty(true);
    setMessage(result.can_generate ? "Layout geometry checked. Unsliced; review in your slicer before printing." : "Review the layout and availability warnings. You can save an invalid draft.");
  });
  const save = () => void run("Saving", async signal => {
    const saved = await api.savePlate(projectId, detail?.id || null, inputBody(), name.trim(), detail?.current_version ?? null, signal);
    const value = await api.getPlate(saved.id, undefined, signal);
    const history = await api.plateVersions(saved.id, 0, signal);
    if (signal.aborted || !alive.current) return;
    apply(value); setVersions(history.items); setMoreVersions(history.items.length === 100); setMessage(`Saved version ${saved.version}. Source files are unchanged.`);
    await loadRecipes(signal);
  });
  const download = () => {
    if (!detail || dirty || detail.archived_at || !detail.version.content.validation.valid) return;
    void run("Generating unsliced 3MF", async signal => {
      const result = await api.downloadPlate(detail, signal);
      if (signal.aborted || !alive.current) return;
      const url = URL.createObjectURL(result.blob), anchor = document.createElement("a");
      anchor.href = url; anchor.download = result.filename;
      document.body.appendChild(anchor);
      try { anchor.click(); }
      finally { anchor.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 60_000); }
      setMessage(`Downloaded unsliced version ${detail.version.version}. Select the printer and review placement, units and settings in your slicer before slicing. Source files are unchanged.`);
    });
  };
  const prepareHandoff = () => {
    if (exportUnavailable || !detail || !slicer || !capabilities.createHandoff) return;
    setHandoff(null);
    void run("Preparing exact plate handoff", async signal => {
      const result = await api.preparePlateHandoff(detail, slicer, signal);
      if (signal.aborted || !alive.current) return;
      setHandoff(result);
      setMessage("Ready to open the saved plate. The link expires shortly; select the printer and review placement, units and settings in your slicer.");
    });
  };
  const search = (append = false) => void run("Loading sources", async signal => {
    const items = await api.plateCandidates(projectId, query.trim(), append ? candidates.length : 0, signal);
    if (signal.aborted || !alive.current) return;
    setCandidates(current => append ? [...current, ...items] : items); setMoreCandidates(items.length === 40);
  });
  const addSource = () => { setPicker(true); setReview(null); setSourceAsset(null); setRevisions([]); search(); };
  const chooseAsset = (asset: Asset) => void run("Loading revisions", async signal => {
    const values = await api.plateRevisions(asset.id, signal);
    if (signal.aborted || !alive.current) return;
    setSourceAsset(asset); setRevisions(values); setReview(null);
  });
  const analyze = (revision: ArtifactRevision) => void run("Checking full STL", async signal => {
    const result = await api.analyzePlateSource(projectId, revision.id, signal);
    if (signal.aborted || !alive.current) return;
    setReview({ source: result.sources[0], units: "mm", quantity: 1, confirmed: false });
  });
  const confirmSource = () => {
    if (!review?.confirmed || disabled) return;
    try {
      const values = review.replaceId ? instances.map(item => item.id === review.replaceId ? { ...item, units: review.units, unit_scale: review.units === "inch" ? 25.4 : 1, transform: null } : item)
        : [...instances, ...newInstances(review.source, review.units, review.quantity)];
      plateInput(null, null, spacing, clearance, values);
      setInstances(values); setSelected(review.replaceId || values[values.length - 1].id); setReview(null); setPicker(false); invalidate();
    } catch (error) { setMessage(error instanceof Error ? error.message : "Unable to add instances."); }
  };
  const lifecycle = (archive: boolean) => {
    if (!detail || !mayDiscard()) return;
    void run(archive ? "Archiving" : "Restoring", async signal => {
      await api.archivePlate(detail.id, archive, signal);
      const value = await api.getPlate(detail.id, undefined, signal);
      if (signal.aborted || !alive.current) return;
      apply(value); await loadRecipes(signal);
    });
  };

  return <section className="rounded-xl border border-panel bg-panel-soft p-4" aria-label="Project plates">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="font-semibold">Plates</h2><p className="text-sm text-muted">Save layouts without changing your source files. No slicing or printer control.</p></div>
      {capabilities.manageContent && <button ref={entry} type="button" className={button} disabled={!!busy} onClick={() => open()}>Make Plate</button>}
    </div>
    <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
      <label className="inline-flex min-h-11 items-center gap-2"><input type="checkbox" checked={archived} disabled={!!busy} onChange={e => setArchived(e.target.checked)} /> Include archived plates</label>
      <button type="button" className={button} disabled={!!busy} onClick={() => void run("Loading plates", signal => loadRecipes(signal))}>Reload plate list</button>
    </div>
    <div className="mt-2 flex flex-wrap gap-2">{recipes.map(recipe => <button type="button" key={recipe.id} className={`${button} max-w-full text-left`} disabled={!!busy} onClick={() => open(recipe.id)}>
      <span className="block break-words font-medium">{recipe.name}</span><span className="text-xs text-muted">v{recipe.current_version}{recipe.archived_at ? " · archived" : ""}</span>
    </button>)}</div>
    {!recipes.length && !busy && <p className="mt-2 text-sm text-muted">No saved plates in this view.</p>}
    {more && <button className={`${button} mt-2`} disabled={!!busy} onClick={() => void run("Loading plates", signal => loadRecipes(signal, true))}>More plates</button>}
    {busy && <div role="status" className="mt-3 flex items-center gap-3 text-sm"><span>{busy}…</span><button className={button} onClick={() => active.current?.abort()}>Cancel operation</button></div>}
    {message && <p role="status" className="mt-3 break-words rounded border border-panel-strong p-3 text-sm">{message}</p>}
    {editing && <div className="mt-4 space-y-4 border-t border-panel pt-4">
      <div className="flex flex-wrap items-center justify-between gap-3"><h3 ref={heading} tabIndex={-1} className="font-semibold outline-none">{detail ? `${detail.name} · version ${detail.version.version}` : "New plate layout"}</h3>
        <button type="button" className={button} disabled={!!busy} onClick={() => { if (mayDiscard()) { setEditing(false); setDirty(false); entry.current?.focus(); } }}>Close editor</button></div>
      {detail && <div className="flex flex-wrap items-center gap-2"><label className="text-sm">Version <select className={input} aria-label="Recipe version" value={detail.version.version} disabled={!!busy} onChange={e => open(detail.id, Number(e.target.value))}>
        {!versions.some(v => v.version === detail.version.version) && <option value={detail.version.version}>Version {detail.version.version}</option>}
        {versions.map(v => <option key={v.id} value={v.version}>Version {v.version}{v.version === detail.current_version ? " · current" : ""}</option>)}</select></label>
        {moreVersions && <button className={button} disabled={!!busy} onClick={() => void run("Loading history", async signal => { const page = await api.plateVersions(detail.id, versions.length, signal); if (!signal.aborted) { setVersions(old => [...old, ...page.items]); setMoreVersions(page.items.length === 100); } })}>Older versions</button>}
        {capabilities.manageContent && <button className={button} disabled={!!busy} onClick={() => lifecycle(!detail.archived_at)}>{detail.archived_at ? "Restore plate" : "Archive plate"}</button>}
        <p className="text-xs text-muted">History is immutable. Saving creates version {detail.current_version + 1}.</p></div>}
      {detail?.archived_at && <p className="text-sm">Archived plate: restore before editing. Source files and history are retained.</p>}
      <fieldset disabled={disabled} className="grid min-w-0 gap-3 sm:grid-cols-2">
        <label className="flex min-w-0 flex-col gap-1 text-sm">Plate name<input className={input} maxLength={200} value={name} onChange={e => { setName(e.target.value); setDirty(true); }} /></label>
        <label className="flex min-w-0 flex-col gap-1 text-sm">Printer preset<select aria-label="Printer preset" className={input} value={target} onChange={e => { setTarget(e.target.value); invalidate(); }}>
          <option value="">{detail ? `Keep saved snapshot · ${detail.version.content.preset.machine.name} · v${detail.version.content.preset.version}` : "Choose a saved printer preset"}</option>
          {presets.filter(p => p.machine_available && !p.archived_at).map(p => <option key={p.id} value={p.id}>{p.label} · v{p.current_version} · {p.snapshot.content.imported.source.name}</option>)}</select></label>
        <NumberField label="Object spacing (mm)" value={spacing} onChange={v => { setSpacing(v); invalidate(); }} disabled={disabled} min={0} max={100} />
        <NumberField label="Bed clearance (mm)" value={clearance} onChange={v => { setClearance(v); invalidate(); }} disabled={disabled} min={0} max={100} />
      </fieldset>
      {morePresets && <button className={button} disabled={!!busy} onClick={() => void run("Loading presets", signal => loadPresets(signal, true))}>More printer presets</button>}
      {!presets.length && !detail && <p className="text-sm text-muted">Import a printer preset under Settings → Machines → Printer presets. Saved presets work while the bridge is offline.</p>}
      {geometry && <p className="text-sm">{presetDimensions(geometry)} · unsliced · review in slicer</p>}
      <p className="text-xs text-muted">Planning limits: 100 instances, 32 unique STL revisions, 256 MiB total and four million triangles; 128 MiB per source. These do not limit library uploads.</p>
      {!readOnly && <div className="flex flex-wrap gap-2"><button type="button" className={button} disabled={disabled || instances.length >= 100} onClick={addSource}>Add STL from Project</button>
        <button type="button" className={button} disabled={disabled || !geometry || !instances.length} onClick={() => layout("arrange")}>Arrange</button>
        <button type="button" className={button} disabled={disabled || !geometry || !instances.length} onClick={() => layout("validate")}>Validate layout</button>
        <button type="button" className={`${button} bg-accent font-medium`} disabled={disabled || !geometry || !instances.length || !name.trim()} onClick={save}>Save recipe version</button></div>}
      {detail && capabilities.exportContent && <div className="space-y-2">
        <button type="button" className={button} disabled={exportUnavailable} onClick={download}>Download unsliced 3MF</button>
        <p className="text-xs text-muted">Exports the selected saved version with separate editable objects. {dirty ? "Save your changes first. " : ""}Sources are rechecked on every export. No printer is automatically selected; choose and verify it in your slicer. Closed, outward-facing STL shells are required; export is limited to 256 MiB and four million triangles including copies.</p>
      </div>}
      {detail && capabilities.createHandoff && <div className="space-y-2 rounded-lg border border-panel-strong p-3" aria-label="Open generated plate">
        <div className="flex flex-wrap items-end gap-2"><label className="flex min-w-0 flex-col gap-1 text-sm">Open plate with<select aria-label="Open plate with" className={input} value={slicer} disabled={!!busy} onChange={e => setSlicer(e.target.value as PlateAdapter | "")}>
          <option value="">Choose a slicer</option>{Object.entries(plateAdapters).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select></label><button className={button} disabled={exportUnavailable || !slicer} onClick={prepareHandoff}>Prepare slicer link</button>
        {handoff && slicer && !exportUnavailable && <a className={`${button} inline-flex items-center bg-accent`} href={handoff.url} referrerPolicy="no-referrer" onClick={event => {
          if (Date.now() >= handoff.expiresAt) { event.preventDefault(); setMessage("Plate handoff expired. Prepare a fresh link."); }
          setHandoff(null);
        }}>Open in {plateAdapters[slicer]}</a>}</div>
        <p className="text-xs text-muted">Requires the matching v5.1 workstation bridge. Opens only this saved unsliced plate; the bridge verifies its exact bytes. No printer or print settings are selected automatically. Choose and verify them in your slicer. Links expire within 90 seconds.</p>
      </div>}
      {picker && !readOnly && <section className="space-y-3 rounded-lg border border-panel-strong bg-panel p-3" aria-label="Select STL revision">
        <div className="flex flex-wrap gap-2"><label className="min-w-0 flex-1"><span className="text-sm">Search Project items</span><input className={`${input} w-full`} value={query} disabled={!!busy} onChange={e => setQuery(e.target.value)} onKeyDown={e => { if (e.key === "Enter") search(); }} /></label>
          <button className={button} disabled={!!busy} onClick={() => search()}>Search items</button><button className={button} disabled={!!busy} onClick={() => { setPicker(false); setReview(null); }}>Close sources</button></div>
        <div className="max-h-44 space-y-1 overflow-auto">{candidates.map(asset => <button className={`${button} block w-full truncate text-left`} key={asset.id} disabled={!!busy} onClick={() => chooseAsset(asset)}>{asset.name} · {asset.filename}</button>)}</div>
        {!candidates.length && <p className="text-sm text-muted">No Project items found. Add existing library items to this Project first.</p>}
        {moreCandidates && <button className={button} disabled={!!busy} onClick={() => search(true)}>More Project items</button>}
        {sourceAsset && <div className="space-y-2"><h4 className="break-words font-medium">{sourceAsset.name}: choose an exact STL revision</h4>
          {revisions.filter(r => /\.stl$/i.test(r.filename)).map(revision => <button type="button" className={`${button} block w-full break-words text-left`} key={revision.id} disabled={!!busy || revision.content_state !== "ready" || !revision.sha256 || revision.size > 128*1024*1024} onClick={() => analyze(revision)}>
            v{revision.revision_number} · {revision.filename}{revision.is_current ? " · current" : " · historical"} · {format(revision.size / 1024 / 1024)} MiB · {revision.content_state}
          </button>)}{!revisions.some(r => /\.stl$/i.test(r.filename)) && <p className="text-sm">This item has no STL primary revision. 3MF/STEP input conversion is not included.</p>}</div>}
      </section>}
      {review && !readOnly && <section className="space-y-3 rounded-lg border border-blue-500 bg-panel p-3" aria-label="Confirm STL dimensions">
        <h4 className="break-words font-semibold">Review dimensions: {review.source.filename}</h4><p className="text-sm">STL does not reliably declare units. Select the intended interpretation; nothing is automatically shrunk to fit.</p>
        <label className="flex flex-col gap-1 text-sm">Source units<select aria-label="Source units" className={input} value={review.units} disabled={!!busy} onChange={e => setReview({ ...review, units: e.target.value as Units, confirmed: false })}><option value="mm">Millimetres</option><option value="inch">Inches (explicit ×25.4 conversion)</option></select></label>
        <p className="text-sm font-medium">Interpreted size: {dimensions(review.source, review.units).map(format).join(" × ")} mm</p>
        <p className="break-all text-xs text-muted">Exact revision {review.source.revision_id} · SHA-256 {review.source.sha256} · {review.source.triangles.toLocaleString()} triangles</p>
        {!review.replaceId && <NumberField label="Quantity" value={review.quantity} min={1} max={100 - instances.length} disabled={!!busy} onChange={v => setReview({ ...review, quantity: v })} />}
        <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={review.confirmed} disabled={!!busy} onChange={e => setReview({ ...review, confirmed: e.target.checked })} /> I confirm these interpreted dimensions.</label>
        <div className="flex flex-wrap gap-2"><button className={button} disabled={disabled || !review.confirmed} onClick={confirmSource}>{review.replaceId ? "Apply reviewed units" : "Add confirmed instances"}</button><button className={button} disabled={!!busy} onClick={() => setReview(null)}>Cancel dimension review</button></div>
      </section>}
      <div className="grid min-w-0 gap-4 xl:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="min-w-0">{geometry ? <PlateCanvas geometry={geometry} instances={instances} selected={selected} disabled={disabled} verdict={verdict} onSelect={setSelected} onChange={changeInstance} /> : <p className="rounded border border-dashed border-panel-strong p-6 text-sm text-muted">Choose a saved printer preset to show the bed.</p>}
          <p className="mt-2 text-sm" role="status">{verdict ? `${checked ? "Current geometry check" : "Saved geometry result"}: ${verdict.valid ? "layout valid" : "review warnings"}. ${checked ? "" : "Source availability must be rechecked before regeneration."}` : "Needs validation after your edits."}</p></div>
        <div className="min-w-0 space-y-3"><h4 className="font-medium">Instances ({instances.length}/100)</h4>
          <ol className="max-h-64 space-y-1 overflow-auto">{instances.map((instance, index) => <li key={instance.id}><button className={`${button} w-full break-words text-left ${selected === instance.id ? "border-blue-500" : ""}`} aria-pressed={selected === instance.id} onClick={() => setSelected(instance.id)}>
            {index + 1}. {instance.source.filename}<span className="block text-xs text-muted">{instance.units} · {instance.transform ? "placed" : "not placed"}</span>
            {verdict?.instances.find(row => row.id === instance.id)?.reasons.map(reason => <span key={reason} className="block text-xs text-amber-600 dark:text-amber-300">{plateReason(reason)}</span>)}</button></li>)}</ol>
          {selectedInstance && <div key={selectedInstance.id} className="space-y-2 rounded border border-panel-strong p-3">
            <p className="break-words text-sm font-medium">Selected: {selectedInstance.source.filename}</p>
            <p className="text-xs text-muted">Source size: {dimensions(selectedInstance.source, selectedInstance.units).map(format).join(" × ")} mm</p>
            <NumberField label="Left X (mm)" value={selectedBounds?.min[0] ?? 0} disabled={disabled} min={-1000000} max={1000000} onChange={v => changeInstance(placeInstance(selectedInstance, v, selectedBounds?.min[1] ?? 0))} />
            <NumberField label="Front Y (mm)" value={selectedBounds?.min[1] ?? 0} disabled={disabled} min={-1000000} max={1000000} onChange={v => changeInstance(placeInstance(selectedInstance, selectedBounds?.min[0] ?? 0, v))} />
            <NumberField label="Z rotation (degrees)" value={selectedInstance.transform?.rotation_z_degrees ?? 0} disabled={disabled} min={-360} max={360} onChange={v => changeInstance(placeInstance(selectedInstance, selectedBounds?.min[0] ?? 0, selectedBounds?.min[1] ?? 0, v))} />
            {!readOnly && <div className="flex flex-wrap gap-2"><button className={button} disabled={disabled} onClick={() => changeInstance(placeInstance(selectedInstance, clearance, clearance))}>Place at bed origin</button>
              <button className={button} disabled={disabled} onClick={() => { setReview({ source: selectedInstance.source, units: selectedInstance.units, quantity: 1, confirmed: false, replaceId: selectedInstance.id }); setPicker(false); }}>Review units</button>
              <button className={button} disabled={disabled || instances.length >= 100} onClick={() => { const copy = { ...selectedInstance, id: newInstanceId(), transform: null }; setInstances(old => [...old, copy]); setSelected(copy.id); invalidate(); }}>Duplicate</button>
              <button className={button} disabled={disabled} onClick={() => { setInstances(old => old.filter(i => i.id !== selectedInstance.id)); setSelected(null); invalidate(); }}>Remove instance</button></div>}
          </div>}
        </div>
      </div>
      {(warnings.length > 0 || statuses.length > 0) && <details className="text-sm" open={warnings.length > 0 || statuses.some(s => !["verified", "requires_byte_check"].includes(s.state) || s.detached)}><summary className="min-h-11 cursor-pointer py-2">Source and target availability</summary>
        <ul className="list-inside list-disc space-y-1">{warnings.map(w => <li key={w}>{plateReason(w)}</li>)}{statuses.map((s, index) => <li className="break-words" key={s.instance_id || s.revision_id || index}>{s.instance_id ? `Instance ${instances.findIndex(i => i.id === s.instance_id) + 1}` : instances.find(i => i.source.revision_id === s.revision_id)?.source.filename || "Source"}: {plateReason(s.state)}{s.detached ? " · detached from Project; not re-added" : ""}</li>)}</ul>
      </details>}
      {detail?.archived_at && capabilities.deletePermanently && <div className="space-y-2 border-t border-panel pt-3 text-sm"><p>Permanently delete recipe metadata/history only. Shared sources stay intact. Recent administrator confirmation is required.</p>
        <label className="flex flex-col gap-1">Type PERMANENTLY DELETE PLATE<input className={input} value={confirmation} onChange={e => setConfirmation(e.target.value)} disabled={!!busy} /></label>
        <button className={button} disabled={!!busy || confirmation !== "PERMANENTLY DELETE PLATE"} onClick={() => void run("Deleting recipe", async signal => { await api.deletePlate(detail.id, confirmation, signal); if (signal.aborted || !alive.current) return; setEditing(false); setDirty(false); setMessage("Recipe metadata/history deleted; source files were not removed."); await loadRecipes(signal); })}>Permanently delete plate</button></div>}
    </div>}
  </section>;
}
