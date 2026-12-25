// Production grid, real workers, synthetic Gerber/Excellon and a bundled STEP assembly.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const { createRequire } = require("node:module");
const playwright = createRequire(process.env.MV_DRIVER || "/deps/package.json")("playwright-core");
const site = process.env.MV_SITE || "/fixtures/site";
const samples = process.env.MV_FAB_SAMPLES;
const step = fs.readFileSync(
  path.join(process.env.MV_WEB || "/web", "node_modules/occt-import-js/test/testfiles/cax-if/as1-oc-214.stp"),
);
const gerber =
  "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.4*%\nD10*\nX0Y0D02*\nX10000000Y0D01*\nX10000000Y5000000D01*\nM02*\n";
const files = {
  "assembly.stp": step,
  "top.gtl": gerber,
  "bottom.gbl": gerber,
  "mask.gbs": gerber,
  "edge.gm1": gerber,
  "map.gbr": gerber,
  "vias.drl": "M48\nMETRIC\nT1C0.45\n%\nG90\nT1\nX1.0Y1.0\nX4.0Y2.5\nM30\n",
  "job.gbrjob": JSON.stringify({
    GeneralSpecs: { LayerNumber: 2, Size: { X: 40, Y: 35 } },
    FilesAttributes: [{}],
  }),
  "part.kicad_mod": '(footprint "Part"(pad "1" smd rect(at 0 0)(size 2 1)(layers "F.Cu")))',
  "library.kicad_sym": '(kicad_symbol_lib (symbol "R" (symbol "R_1_1" (rectangle(start -2 -4)(end 2 4)))))',
  "test.kicad_pro": JSON.stringify({ sheets: [["id", "sheet"]], net_settings: { classes: [{}] } }),
  "local.kicad_prl": JSON.stringify({ board: { active_layer: 1, hidden_nets: [] } }),
};
if (samples) {
  for (const name of fs.readdirSync(samples))
    if (/\.(g\w+|drl|kicad_\w+)$/i.test(name)) files[name] = fs.readFileSync(path.join(samples, name));
}
const csp =
  "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'none'";
async function run(engine) {
  const browser = await playwright[engine].launch({ headless: true });
  const entries = Object.entries(files).map(([filename, file], i) => ({
    id: String(i),
    current_revision_id: "revision-" + i,
    filename,
    name: filename,
    size: Buffer.byteLength(file),
    url: "/file/" + i,
    mime: "application/octet-stream",
    tags: [],
    supporting_file_count: 0,
    preview_status: "pending",
  }));
  const page = await browser.newPage({ viewport: { width: 1440, height: 940 } });
  const requests = [],
    errors = [],
    saved = new Map();
  page.on("pageerror", (e) => errors.push(e.message));
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, "http://localhost"),
      p = url.pathname;
    const send = (type, data, status = 200) => {
      res.writeHead(status, {
        "Content-Type": type,
        "Content-Security-Policy": csp,
        "Cache-Control": "no-store",
      });
      res.end(data);
    };
    const json = (data) => send("application/json", JSON.stringify(data));
    if (p === "/favicon.ico") return send("text/plain", "", 204);
    if (p === "/api/assets") return json(entries);
    if (["/api/tags", "/api/folders", "/api/machines"].includes(p)) return json([]);
    if (p === "/api/settings/preview-policy")
      return json({
        automatic_step_enabled: true,
        queue_limit: 8,
        automatic_max_bytes: 16 * 1024 ** 2,
        automatic_memory_bytes: 128 * 1024 ** 2,
        automatic_max_triangles: 100000,
        automatic_timeout_seconds: 10,
        detail_max_bytes: 64 * 1024 ** 2,
        detail_memory_bytes: 256 * 1024 ** 2,
        detail_max_triangles: 500000,
        detail_timeout_seconds: 30,
      });
    const match = /^\/api\/(?:asset|file|cached)\/(\d+)/.exec(p);
    if (match) {
      const id = match[1],
        asset = entries[Number(id)];
      if (p.endsWith("/machines")) return json({ associations: [], asset_id: id });
      if (p.startsWith("/api/cached/")) return send("image/png", saved.get(id));
      if (p.endsWith("/file") || p.startsWith("/api/file/")) {
        requests.push(id);
        return send("application/octet-stream", files[asset.filename]);
      }
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const body = Buffer.concat(chunks);
      if (p.endsWith("/preview-state")) {
        const update = JSON.parse(body);
        if (update.status !== "pending") errors.push([asset.filename, update]);
        return json(asset);
      }
      if (p.endsWith("/thumbnail-generated")) {
        if (!body.includes("revision_id") || !body.includes(asset.current_revision_id))
          errors.push("missing revision");
        if ((id === "0") !== body.includes("mesh-v2")) errors.push("wrong renderer");
        const start = body.indexOf(Buffer.from([137, 80, 78, 71])),
          end = body.indexOf("IEND", start);
        if (start < 0 || end < 0 || saved.has(id)) errors.push("invalid or duplicate thumbnail " + id);
        saved.set(id, body.subarray(start, end + 8));
        return json(
          Object.assign(asset, {
            thumb_url: "/cached/" + id,
            preview_source: id === "0" ? "generated_mesh_v2" : "generated",
            preview_status: "ready",
          }),
        );
      }
    }
    const file = path.resolve(site, p === "/" ? "index.html" : p.slice(1));
    if (!file.startsWith(site + "/") || !fs.existsSync(file)) {
      errors.push(p);
      return send("text/plain", "", 404);
    }
    return send(
      p.endsWith(".js")
        ? "text/javascript"
        : p.endsWith(".css")
          ? "text/css"
          : p.endsWith(".wasm")
            ? "application/wasm"
            : "text/html",
      fs.readFileSync(file),
    );
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const origin = "http://127.0.0.1:" + server.address().port;
  await page.addInitScript(() => {
    window.__MAKERSVAULT_CONFIG__ = { apiUrl: location.origin + "/api" };
  });
  const card = (id) => page.locator('[data-asset-id="' + id + '"]');
  page.setDefaultTimeout(15000);
  try {
    await page.goto(origin + "/?library&disabled");
    await card(0).getByText("Preview generation disabled").waitFor();
    await card(1).getByText("Preview generation disabled").waitFor();
    assert.equal(requests.length, 0);
    await page.goto(origin + "/?library");
    await card(1).getByText("Preview drawing").waitFor();
    assert.equal(requests.length, 0);
    await card(1).getByText("Preview drawing").click();
    await card(1).locator("img").waitFor();
    assert.deepEqual(requests, ["1"]);
    await page.goto(origin + "/?library&automatic");
    await card(0).locator('img[src$="/cached/0"]').waitFor();
    // The grid sorts by name. The final entry in the API response may be visible.
    const lastCard = page.locator("[data-asset-id]").last();
    const lastId = await lastCard.getAttribute("data-asset-id");
    assert(lastId && (await lastCard.boundingBox()).y > page.viewportSize().height);
    assert(!requests.includes(lastId), "off-screen card started early");
    for (const asset of entries) {
      const tile = card(asset.id);
      await tile.scrollIntoViewIfNeeded();
      const img = tile.locator('img[src$="/cached/' + asset.id + '"]');
      await img.waitFor();
      const drawn = await img.evaluate(async (img) => {
        await img.decode();
        const c = document.createElement("canvas"),
          ctx = c.getContext("2d");
        c.width = img.naturalWidth;
        c.height = img.naturalHeight;
        ctx.drawImage(img, 0, 0);
        const data = ctx.getImageData(0, 0, c.width, c.height).data;
        let n = 0;
        for (let i = 4; i < data.length; i += 4) if (data[i + 1] !== data[1]) n++;
        return n;
      });
      assert(drawn > 40, asset.filename + " blank preview");
    }
    assert.equal(saved.size, entries.length);
    assert.equal(requests.length, entries.length);
    await page.reload();
    await card(0).locator('img[src$="/cached/0"]').waitFor();
    await card(1).locator('img[src$="/cached/1"]').waitFor();
    assert.equal(requests.length, entries.length, "reload used cached images");
    await card(1).dblclick();
    await page.locator('canvas[aria-label*="KiCad preview"]').waitFor();
    assert.equal(requests.length, entries.length + 1);
    assert.equal(requests.at(-1), "1");
    assert.deepEqual(errors, []);
    console.log(engine, entries.length, "cards, cache reuse, on-demand, disabled and detail passed");
  } catch (err) {
    console.error({
      engine,
      errors,
      requests,
      saved: [...saved.keys()],
      missing: entries.filter((a) => !saved.has(a.id)).map((a) => a.filename),
    });
    throw err;
  } finally {
    await browser.close();
    server.close();
  }
}
(async () => {
  for (const engine of ["chromium", "firefox", "webkit"]) await run(engine);
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
