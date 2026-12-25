import React from "react";
import { ChevronDown, ChevronRight, Folder as FolderIcon, Search, X } from "lucide-react";
import { type Asset, type Folder, addProjectItem, listFolders, listProjectCandidates, UnauthorizedError } from "../lib/api";
import { buildFolderTrail } from "../lib/organization";

const PAGE_SIZE = 40;
type Props = {
  projectId: string;
  onAdded: () => void;
  onClose: () => void;
  onUnauthorized?: () => void;
};

export default function ProjectCandidatePicker({ projectId, onAdded, onClose, onUnauthorized }: Props) {
  const [folders, setFolders] = React.useState<Folder[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [search, setSearch] = React.useState("");
  const [adding, setAdding] = React.useState<string | null>(null);
  const addingRef = React.useRef(false);
  const searchRef = React.useRef<HTMLInputElement>(null);
  const report = React.useCallback((failure: unknown) => {
    if (failure instanceof UnauthorizedError) onUnauthorized?.();
    else setError(failure instanceof Error ? failure.message : "Unable to load Project candidates");
  }, [onUnauthorized]);
  React.useEffect(() => {
    let cancelled = false;
    const previous = document.activeElement as HTMLElement | null;
    searchRef.current?.focus();
    listFolders().then(value => { if (!cancelled) setFolders(value); }).catch(failure => {
      if (!cancelled) report(failure);
    }).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; previous?.focus(); };
  }, [report]);

  const add = async (asset: Asset) => {
    if (addingRef.current) return false;
    addingRef.current = true;
    setAdding(asset.id);
    setError("");
    try {
      await addProjectItem(projectId, asset.id);
      onAdded();
      return true;
    } catch (failure) {
      report(failure);
      return false;
    } finally {
      addingRef.current = false;
      setAdding(null);
    }
  };
  const children = React.useMemo(() => {
    const ids = new Set(folders.map(folder => folder.id));
    const result = new Map<string, Folder[]>();
    for (const folder of folders) {
      const parent = folder.parent_id && ids.has(folder.parent_id) ? folder.parent_id : "";
      if (!result.has(parent)) result.set(parent, []);
      result.get(parent)!.push(folder);
    }
    for (const values of result.values()) values.sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
    return result;
  }, [folders]);
  const listing = { projectId, folders, adding, add, report };

  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Add existing Project items"
    onKeyDown={event => {
      if (event.key === "Escape") { event.stopPropagation(); onClose(); }
      if (event.key === "Tab") {
        const nodes = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)'));
        if (event.shiftKey && document.activeElement === nodes[0]) { event.preventDefault(); nodes[nodes.length - 1]?.focus(); }
        else if (!event.shiftKey && document.activeElement === nodes[nodes.length - 1]) { event.preventDefault(); nodes[0]?.focus(); }
      }
    }}>
    <section className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-panel-strong bg-panel shadow-xl">
      <header className="flex items-center justify-between gap-3 border-b border-panel p-4">
        <div><h2 className="font-semibold">Add existing Project items</h2><p className="text-xs text-muted">Expand a folder to choose models. Files stay in their folders and keep one shared history.</p></div>
        <button type="button" className="grid h-9 w-9 shrink-0 place-items-center rounded-md border border-panel-strong" onClick={onClose} aria-label="Close"><X className="h-4 w-4" /></button>
      </header>
      <form className="flex gap-2 border-b border-panel p-4" onSubmit={event => { event.preventDefault(); setSearch(query.trim()); }}>
        <label className="flex min-w-0 flex-1 items-center gap-2 rounded-md border border-panel-strong bg-panel-soft px-3"><Search className="h-4 w-4" /><input ref={searchRef} aria-label="Search available models" className="min-w-0 flex-1 bg-transparent py-2 outline-none" maxLength={200} value={query} onChange={event => setQuery(event.target.value)} placeholder="Search all folders" /></label>
        <button className="rounded-md border border-panel-strong px-3 py-2 text-sm">Search</button>
        {search && <button type="button" className="rounded-md border border-panel-strong px-3 py-2 text-sm" onClick={() => { setQuery(""); setSearch(""); }}>Browse folders</button>}
      </form>
      {error && <p role="alert" className="px-4 pt-3 text-sm text-red-600">{error}</p>}
      <div className="flex-1 overflow-auto p-4">
        {loading ? <p role="status">Loading folders…</p> : search ?
          <CandidateList key={`search:${search}`} {...listing} query={search} /> : <>
            <FolderBranch {...listing} label="Unfiled models" childrenByParent={children} ancestors={[]} />
            <FolderBranches {...listing} childrenByParent={children} ancestors={[]} />
          </>}
      </div>
    </section>
  </div>;
}

type ListingProps = {
  projectId: string; folders: Folder[]; adding: string | null;
  add: (asset: Asset) => Promise<boolean>; report: (error: unknown) => void;
};
type BranchProps = ListingProps & { childrenByParent: Map<string, Folder[]>; ancestors: string[] };

function FolderBranches(props: BranchProps) {
  const [visible, setVisible] = React.useState(PAGE_SIZE);
  const children = props.childrenByParent.get(props.ancestors[props.ancestors.length - 1] || "") || [];
  return <>{children.slice(0, visible).filter(folder => !props.ancestors.includes(folder.id)).map(folder =>
    <FolderBranch key={folder.id} {...props} folder={folder} label={folder.name} />)}
    {visible < children.length && <button type="button" className="m-2 rounded border border-panel-strong px-3 py-1 text-sm" onClick={() => setVisible(value => value + PAGE_SIZE)}>Show more folders</button>}
  </>;
}

function FolderBranch({ folder, label, ...props }: BranchProps & { folder?: Folder; label: string }) {
  const [expanded, setExpanded] = React.useState(false);
  const id = React.useId();
  return <section className="my-1 rounded-lg border border-panel">
    <button type="button" aria-expanded={expanded} aria-controls={id} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm font-medium" onClick={() => setExpanded(value => !value)}>
      {expanded ? <ChevronDown className="h-4 w-4 shrink-0" /> : <ChevronRight className="h-4 w-4 shrink-0" />}<FolderIcon className="h-4 w-4 shrink-0" /><span className="truncate">{label}</span>
    </button>
    {expanded && <div id={id} className="border-t border-panel pl-4 pr-2 pb-2">
      {folder && <FolderBranches {...props} ancestors={[...props.ancestors, folder.id]} />}
      <CandidateList {...props} folderId={folder?.id} unfiled={!folder} />
    </div>}
  </section>;
}

function CandidateList({ projectId, folders, adding, add, report, folderId, unfiled, query }: ListingProps & { folderId?: string; unfiled?: boolean; query?: string }) {
  const [items, setItems] = React.useState<Asset[]>([]);
  const [offset, setOffset] = React.useState(0);
  const [hasMore, setHasMore] = React.useState(false);
  const [loading, setLoading] = React.useState(true);
  const [failed, setFailed] = React.useState(false);
  const request = React.useRef<AbortController | null>(null);
  const load = React.useCallback(async (start: number) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setFailed(false);
    try {
      const result = await listProjectCandidates(projectId, { folder_id: folderId, unfiled, q: query, offset: start, limit: PAGE_SIZE, signal: controller.signal });
      if (controller.signal.aborted) return;
      setItems(current => start ? [...current, ...result.items.filter(item => !current.some(existing => existing.id === item.id))] : result.items);
      setOffset(result.nextOffset ?? start + result.items.length);
      setHasMore(result.hasMore);
    } catch (failure) {
      if (!controller.signal.aborted) { setFailed(true); report(failure); }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [projectId, folderId, unfiled, query, report]);
  React.useEffect(() => { void load(0); return () => request.current?.abort(); }, [load]);
  return <div className="space-y-2 py-2">
    {items.map(asset => <div key={asset.id} className="flex items-center justify-between gap-3 rounded-lg border border-panel p-3">
      <div className="min-w-0"><p className="truncate font-medium">{asset.name}</p><p className="truncate text-xs text-muted">{asset.filename}</p>
        {query && <p className="truncate text-xs text-muted">{buildFolderTrail(asset.folder_id, folders).map(folder => folder.name).join(" / ") || "Unfiled models"}</p>}
      </div>
      <button type="button" className="rounded-md bg-accent px-3 py-2 text-sm font-medium disabled:opacity-50" disabled={Boolean(adding) || loading} onClick={async () => {
        if (await add(asset)) {
          setItems(current => current.filter(item => item.id !== asset.id));
          // Excluding a newly added membership shifts subsequent server offsets.
          setOffset(value => Math.max(0, value - 1));
        }
      }}>{adding === asset.id ? "Adding…" : "Add"}</button>
    </div>)}
    {loading && <p role="status" className="px-3 text-sm text-muted">Loading available models…</p>}
    {!loading && !failed && !items.length && <p className="px-3 text-sm text-muted">{query ? "No available models match this search." : "No available models directly in this folder."}</p>}
    {(hasMore || failed) && <button type="button" className="rounded border border-panel-strong px-3 py-1 text-sm disabled:opacity-50" disabled={loading || Boolean(adding)} onClick={() => void load(offset)}>{failed ? "Retry loading" : "Load more models"}</button>}
  </div>;
}
