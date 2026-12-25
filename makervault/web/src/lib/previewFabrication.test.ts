import { describe, expect, it } from "vitest";
import { drawingExtension, drawingLabels, kiCadAccept } from "./kiCadFormats";
import { fabricationPlot, summaryRows } from "./previewFabrication";
import { plotKiCad } from "./previewKiCad";
import type { PreviewLimits } from "./previewTypes";

const limits: PreviewLimits = {
  maxBytes: 16 * 1024 ** 2,
  maxTriangles: 100000,
  maxExpandedBytes: 0,
  maxEntries: 0,
  maxMemoryBytes: 128 * 1024 ** 2,
};
const encode = (s: string) => new TextEncoder().encode(s).buffer;
const head = "%FSLAX46Y46*%\n%MOMM*%\n%LPD*%\n";
const draw = "%ADD10C,0.2*%\nD10*\nX1000000Y2000000D02*\nX5000000Y3000000D01*\n";
const holes =
  "M48\n; FORMAT={-:-/ absolute / metric / decimal}\nMETRIC\nT1C0.5\n%\nG90\nG05\nT1\nX12.0Y-10.0\nX6.0Y-4.0G85X10.0Y-4.0\nM30\n";

describe("KiCad manufacturing files", () => {
  it("recognizes both sides and numbered Protel layers, maps and drills in the picker", () => {
    for (const ext of "gtl gbl gbs gts gbp gtp gbo gto gm1 gko g1 g32 gbr gbrjob drl xln kicad_mod kicad_sym kicad_pro kicad_prl".split(
      " ",
    )) {
      expect(drawingExtension("project.V1." + ext.toUpperCase())).toBe(ext);
      expect(kiCadAccept.split(",")).toContain("." + ext);
      expect(drawingLabels[ext]).toBeTruthy();
    }
    for (const bad of ["a.gbl.txt", "gm1", "a.__proto__", "b.gcode", "a.g33", "tool.nc"])
      expect(drawingExtension(bad)).toBe("");
  });
  it("plots traces and flashes at the specified precision with accurate extents", () => {
    const image = fabricationPlot(head + draw + "X6000000Y3000000D03*\nM02*\n", limits, false);
    expect(image.x0).toBeCloseTo(0.9);
    expect(image.x1).toBeCloseTo(6.1);
    expect(image.graphics.map((g) => g.type)).toEqual(["imagePath", "imageShape"]);
  });
  it("reads copper regions, arcs, and a multi-primitive aperture", () => {
    const image = fabricationPlot(
      head +
        "%AMcustom*1,1,1,0,0*1,1,1,1,0*%\n%ADD11custom*%\n" +
        draw +
        "G36*\nX1000000Y0D02*\nX2000000Y0D01*\nX2000000Y2000000D01*\nX1000000Y0D01*\nG37*\nG75*\nG02*\nX0Y1000000I-1000000J0D01*\nD11*\nX1000000Y1000000D03*\nM02*\n",
      limits,
      false,
    );
    expect(image.graphics).toContainEqual(expect.objectContaining({ type: "imageRegion" }));
    expect(
      image.graphics.some((g) => g.type === "imagePath" && g.segments.some((s) => s.type === "arc")),
    ).toBe(true);
    expect(
      image.graphics.some(
        (g) => g.type === "imageShape" && g.shape.type === "layeredShape" && g.shape.shapes.length === 2,
      ),
    ).toBe(true);
  });
  it("preserves Excellon tool diameters, negative Y and G85 slots", () => {
    const image = fabricationPlot(holes, limits, true);
    expect(image.graphics[0]).toMatchObject({
      type: "imageShape",
      shape: { type: "circle", cx: 12, cy: -10, r: 0.25 },
    });
    expect(image.graphics[1]).toMatchObject({
      type: "imagePath",
      width: 0.5,
      segments: [{ start: [6, -4], end: [10, -4] }],
    });
  });
  it("rejects mismatched, incomplete, ambiguous and over-budget inputs", () => {
    for (const source of [
      "",
      "not a layer",
      head + draw,
      holes,
      head + "%LPC*%\n" + draw + "M02*\n",
      head + "%ADD10P,1X99999999*%\nD10*\nX1Y1D03*\nM02*\n",
      head + "%AMbig*5,1,99999999,0,0,1,0*%\n%ADD10big*%\nD10*\nX1Y1D03*\nM02*\n",
    ])
      expect(() => fabricationPlot(source, limits, false)).toThrow();
    expect(() => fabricationPlot(head + draw + "M02*\n", { ...limits, maxMemoryBytes: 2048 }, false)).toThrow(
      "budget",
    );
    expect(() => fabricationPlot(holes, { ...limits, maxTriangles: 1 }, true)).toThrow("budget");
  });
  it("summarizes numeric settings without interpreting file paths or arbitrary content", () => {
    const rows = summaryRows(
      JSON.stringify({
        GeneralSpecs: { Size: { X: 15.25, Y: 8 }, LayerNumber: 4 },
        FilesAttributes: [{ Path: "../../never" }],
      }),
      "gbrjob",
    );
    expect(rows).toEqual([
      ["Board", "15.25 × 8 mm"],
      ["Copper layers", "4"],
      ["Plot files", "1"],
    ]);
    expect(
      summaryRows('{"board":{"design_settings":{"rules":{"min_clearance":0.25}}}}', "kicad_pro"),
    ).toEqual([["Min clearance", "0.25 mm"]]);
    expect(summaryRows('{"board":{"active_layer":0,"auto_track_width":false}}', "kicad_prl")).toEqual([
      ["Active layer", "0"],
      ["Auto width", "Off"],
    ]);
    expect(() => summaryRows('{"GeneralSpecs":{"LayerNumber":"bogus"}}', "gbrjob")).toThrow();
  });
  it("fits standalone rectangular pads and labels a representative library symbol", () => {
    const fp = plotKiCad(
      encode('(footprint "x" (layer "F.Cu")(pad "1" smd rect(at 2 0 90)(size 2 4)(layers "F.Cu")))'),
      limits,
    );
    expect(fp.right - fp.left).toBeCloseTo(4, 1);
    expect(fp.bottom - fp.top).toBeCloseTo(2, 1);
    const sym = plotKiCad(
      encode(
        '(kicad_symbol_lib(symbol "V"(power)(symbol "V_1_1"(pin(at 0 0)))) (symbol "C" (symbol "C_1_1"(rectangle(start -1 2)(end 1 3)))))',
      ),
      limits,
    );
    expect(sym.caption).toBe("C · 2 symbols");
    expect(sym.lines[0].points[0]).toEqual([-1, -2]);
  });
});
