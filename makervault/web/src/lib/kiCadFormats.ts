// Keep these in sync with the server's card policy. Archive membership still
// requires a matching .kicad_pcb or .kicad_sch beside the project descriptor.
export const gerberLayers: Record<string, string> = {
  gbr: "Gerber",
  ger: "Gerber",
  gerber: "Gerber",
  gtl: "Front copper",
  gbl: "Back copper",
  gts: "Front mask",
  gbs: "Back mask",
  gtp: "Front paste",
  gbp: "Back paste",
  gto: "Front silkscreen",
  gbo: "Back silkscreen",
  gko: "Board outline",
  gml: "Milling",
  gm1: "Board outline",
};
for (let i = 2; i <= 9; i++) gerberLayers["gm" + i] = "Mechanical " + i;
for (let i = 1; i <= 32; i++) gerberLayers["g" + i] = "Inner copper " + i;

export const drillExtensions = new Set(["drl", "xln", "exc"]);
export const summaryExtensions = new Set(["gbrjob", "kicad_pro", "kicad_prl"]);
export const drawingLabels: Record<string, string> = {
  ...gerberLayers,
  ...Object.fromEntries(Array.from(drillExtensions, (ext) => [ext, "Drill file"])),
  gbrjob: "Gerber job",
  kicad_pcb: "PCB layout",
  kicad_sch: "Schematic",
  kicad_pro: "Project settings",
  kicad_prl: "Local settings",
  kicad_mod: "Footprint",
  kicad_sym: "Symbol library",
};
export const kiCadAccept = Object.keys(drawingLabels)
  .map((ext) => "." + ext)
  .join(",");

export function drawingExtension(name: string) {
  const ext = /\.([^.]+)$/.exec(name)?.[1].toLowerCase() || "";
  return Object.prototype.hasOwnProperty.call(drawingLabels, ext) ? ext : "";
}
