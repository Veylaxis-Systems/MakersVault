import type { UploadEntry } from "./uploadTree";

export function projectFolder(entries: UploadEntry[]) {
  const projects = entries.filter((entry) => entry.relativePath.toLowerCase().endsWith(".kicad_pro"));
  if (projects.length !== 1) return null;
  const path = projects[0].relativePath;
  const stem = path.slice(0, -".kicad_pro".length);
  const parts = stem.split("/");
  // Don't turn a mixed drop or a parent directory containing a project into a single upload.
  if (parts.length > 2 || !parts[parts.length - 1]) return null;
  const prefix = parts.length === 2 ? parts[0] + "/" : "";
  if (
    !entries.every((entry) => (prefix ? entry.relativePath.startsWith(prefix) : !entry.relativePath.includes("/")))
  )
    return null;
  if (!entries.some((entry) => [stem + ".kicad_pcb", stem + ".kicad_sch"].includes(entry.relativePath)))
    return null;
  return { name: parts[parts.length - 1], prefix };
}

export async function archiveFolder(entries: UploadEntry[]): Promise<UploadEntry> {
  const project = projectFolder(entries);
  if (!project) throw new Error("Select a single KiCad project folder.");
  const size = entries.reduce((sum, entry) => sum + entry.file.size, 0);
  if (size > 512 * 1024 * 1024 || entries.length > 4096) {
    throw new Error(
      "This folder is too large to bundle here. Use File → Archive Project in KiCad and upload the ZIP.",
    );
  }
  const { Zip, ZipPassThrough } = await import("fflate");
  const chunks: BlobPart[] = [];
  const seen = new Set<string>();
  let complete = false;
  const zip = new Zip((error, chunk, final) => {
    if (error) throw error;
    chunks.push(new Blob([chunk]));
    complete = final;
  });
  for (const entry of entries) {
    const path = entry.relativePath.slice(project.prefix.length);
    const key = path.toLowerCase();
    if (
      seen.has(key) ||
      /[\\:<>"|?*\x00-\x1f]/.test(path) ||
      path.split("/").some((part) => !part || part.endsWith(".") || part.endsWith(" "))
    ) {
      throw new Error(
        "The folder contains an unsafe or duplicate path. Check the filenames or use KiCad’s archive tool.",
      );
    }
    seen.add(key);
    // Store bytes incrementally. Never decompress nested files or block the UI
    // compressing large models. Use stable timestamps for revision deduplication.
    const member = new ZipPassThrough(path);
    member.mtime = new Date(2000, 0, 1);
    zip.add(member);
    for (let offset = 0; offset < entry.file.size; offset += 1024 * 1024) {
      const bytes = await entry.file.slice(offset, offset + 1024 * 1024).arrayBuffer();
      member.push(new Uint8Array(bytes));
    }
    member.push(new Uint8Array(), true);
  }
  zip.end();
  if (!complete) throw new Error("Couldn’t finish creating the project archive.");
  const filename = project.name + ".zip";
  return { file: new File(chunks, filename, { type: "application/zip" }), relativePath: filename };
}
