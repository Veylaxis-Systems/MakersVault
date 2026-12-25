import { describe, expect, it } from "vitest";
import { unzipSync, strFromU8 } from "fflate";
import { archiveFolder, projectFolder } from "./kiCadArchive";
import { plotKiCad } from "./previewKiCad";

const file = (relativePath: string, content = "{}") => ({
  file: new File([content], relativePath.split("/").pop()!),
  relativePath,
});
const entries = [
  file("Flight/fc.kicad_pro"),
  file("Flight/fc.kicad_pcb", "(kicad_pcb)"),
  file("Flight/parts.pretty/usb.kicad_mod", "local footprint"),
  file("Flight/board.zip", "nested"),
];
const limits = {
  maxBytes: 1000000,
  maxTriangles: 1000,
  maxExpandedBytes: 100000,
  maxMemoryBytes: 1000000,
  maxEntries: 100,
};
const encode = (source: string) => new TextEncoder().encode(source).buffer;

describe("KiCad archive uploads", () => {
  it("bundles just one design with stable path names and nested files", async () => {
    const entry = await archiveFolder(entries);
    expect(entry.relativePath).toBe("fc.zip");
    const members = unzipSync(new Uint8Array(await entry.file.arrayBuffer()));
    expect(Object.keys(members)).toEqual([
      "fc.kicad_pro",
      "fc.kicad_pcb",
      "parts.pretty/usb.kicad_mod",
      "board.zip",
    ]);
    expect(strFromU8(members["parts.pretty/usb.kicad_mod"])).toBe("local footprint");
    expect(strFromU8(members["board.zip"])).toBe("nested");
    expect(await (await archiveFolder(entries)).file.arrayBuffer()).toEqual(await entry.file.arrayBuffer());
  });
  it("keeps mixed drops, ambiguous roots and partial projects on the normal path", () => {
    expect(projectFolder([...entries, file("other/file")])).toBeNull();
    expect(projectFolder([...entries, file("Flight/other.kicad_pro")])).toBeNull();
    expect(projectFolder([entries[0]])).toBeNull();
    expect(projectFolder([file("fc.kicad_pro"), file("fc.kicad_sch")])?.name).toBe("fc");
  });
  it("refuses ambiguous paths before upload", async () => {
    await expect(archiveFolder([...entries, file("Flight/../file")])).rejects.toThrow("unsafe");
    await expect(archiveFolder([...entries, file("Flight/FC.kicad_pcb")])).rejects.toThrow("duplicate");
  });
});

describe("KiCad previews", () => {
  it("places footprint pads and filters copper layers", () => {
    const source = encode(
      '(kicad_pcb (segment (layer "B.Cu") (start 1 2)(end 5 4)) (footprint "usb" (at 10 20 90) (pad "1" smd circle(at 2 0)(size 1 1)(layers "F.Cu"))))',
    );
    expect(plotKiCad(source, limits).lines[0].points[0]).toEqual([10, 18]);
    expect(plotKiCad(source, limits, true).lines[0].points).toEqual([
      [1, 2],
      [5, 4],
    ]);
  });
  it("renders embedded schematic symbols with no external resolution", () => {
    const sheet = encode(
      '(kicad_sch (lib_symbols(symbol "x" (symbol "x_1_1"(rectangle(start 0 0)(end 1 2))))) (symbol (lib_id "x")(at 4 5)(property "Reference" "U1" (at 2 3))) (wire (pts (xy 4 5)(xy 5 5))))',
    );
    const plot = plotKiCad(sheet, limits);
    expect(plot.lines).toHaveLength(2);
    expect(plot.lines[0].points[2]).toEqual([5, 3]);
    expect(plot.labels[0].text).toBe("U1");
  });
  it.each(["(kicad_pcb (", "(unrelated)", "(kicad_sch)", "(kicad_pcb (via(at NaN 5)))", "(".repeat(100)])(
    "rejects malformed or empty drawings",
    (source) => {
      expect(() => plotKiCad(encode(source), limits)).toThrow();
    },
  );
  it("respects the memory budget", () => {
    expect(() => plotKiCad(encode("(kicad_sch)"), { ...limits, maxMemoryBytes: 1 })).toThrow("budget");
  });
});
