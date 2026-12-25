// A closed stepped shaft, with enough thin facets to reproduce the old card's striping.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const { chromium, firefox, webkit } = createRequire(process.env.MV_DRIVER || "/deps/package.json")(
  "playwright-core",
);
const site = process.env.MV_SITE || "/fixtures/site";
const origin = "https://mesh.example.test";
const { zipSync, strToU8 } = createRequire(path.join(process.env.MV_WEB || "/web", "package.json"))("fflate");

function shaft(segments) {
  const profile = [
    [-2, 0],
    [-2, 0.93],
    [-1.93, 1],
    [0.25, 1],
    [0.25, 1.37],
    ...Array.from({ length: 92 }, (_, i) => [0.31 + (0.49 * i) / 91, 1.43]),
    [0.86, 1.37],
    [0.86, 0.77],
    [1.92, 0.77],
    [2, 0.69],
    [2, 0],
  ];
  const triangles = segments * (profile.length - 2) * 2;
  const data = Buffer.alloc(84 + triangles * 50);
  data.writeUInt32LE(triangles, 80);
  let pos = 84;
  const triangle = (...points) => {
    pos += 12;
    for (const v of points.flat()) {
      data.writeFloatLE(v, pos);
      pos += 4;
    }
    pos += 2;
  };
  const ring = (i) => {
    const a = (2 * Math.PI * (i % segments)) / segments;
    return profile.map(([z, r]) => [Math.sin(a) * r, Math.cos(a) * r, z]);
  };
  for (let i = 0; i < segments; i++) {
    const a = ring(i),
      b = ring(i + 1);
    for (let j = 1; j < profile.length; j++) {
      if (j > 1) triangle(a[j - 1], a[j], b[j - 1]);
      if (j < profile.length - 1) triangle(a[j], b[j], b[j - 1]);
    }
  }
  assert.equal(pos, data.length);
  return data;
}

async function run(browser, engine) {
  const model = shaft(120);
  const dense = shaft(500);
  const large = shaft(1700);
  assert(large.length > 16 * 1024 ** 2 && large.readUInt32LE(80) === 340000);
  // A compressed model can be small on disk but still exceed the first pass.
  const body =
    '<vertex x="0" y="0" z="0"/><vertex x="0.001" y="0" z="0"/><vertex x="0" y="0.001" z="0"/><vertex x="1" y="1" z="0"/>';
  const faces = '<triangle v1="0" v2="1" v3="2"/>'.repeat(100001) + '<triangle v1="0" v2="1" v3="3"/>';
  const assembly = Buffer.from(
    zipSync({
      "3D/3dmodel.model": strToU8(
        '<model><resources><object id="1"><mesh><vertices>' +
          body +
          "</vertices><triangles>" +
          faces +
          '</triangles></mesh></object></resources><build><item objectid="1"/></build></model>',
      ),
    }),
  );
  assert.equal(model.readUInt32LE(80), 24000);
  assert.equal(dense.readUInt32LE(80), 100000);
  const page = await browser.newPage({ viewport: { width: 1220, height: 700 } });
  page.setDefaultTimeout(12000);
  const errors = [];
  const order = [];
  const cases = new Map();
  let releaseSmall;
  const smallStarted = new Promise((resolve) => {
    releaseSmall = resolve;
  });
  const asset = {
    id: "shaft",
    filename: "shaft.stl",
    mime: "model/stl",
    url: "/file/shaft.stl",
    current_revision_id: "rev",
    name: "Shaft",
    size: model.length,
    tags: [],
    supporting_file_count: 0,
    preview_status: "pending",
  };
  const placeholder = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    "base64",
  );
  let png,
    loads = 0,
    saves = 0;
  page.on("pageerror", (err) => errors.push(err.message));
  await page.route("**/*", async (route) => {
    const req = route.request(),
      url = new URL(req.url()),
      p = url.pathname;
    if (url.origin !== origin) {
      errors.push(url.origin);
      return route.abort();
    }
    if (!p.startsWith("/api/")) {
      const file = path.resolve(site, p === "/" ? "index.html" : p.slice(1));
      if (!file.startsWith(site + "/") || !fs.existsSync(file)) return route.abort();
      return route.fulfill({
        path: file,
        contentType: p.endsWith(".js") ? "text/javascript" : p.endsWith(".css") ? "text/css" : "text/html",
      });
    }
    const json = (obj) => route.fulfill({ json: obj });
    if (["/api/tags", "/api/folders", "/api/machines"].includes(p)) return json([]);
    if (p === "/api/assets" && cases.size) return json([...cases.values()].map((item) => item.asset));
    if (p === "/api/assets")
      return json([
        asset,
        {
          ...asset,
          id: "embed",
          filename: "embedded.3mf",
          url: "/file/embedded.3mf",
          thumb_url: "/embedded",
          preview_status: "ready",
          preview_source: "embedded",
        },
      ]);
    if (p === "/api/settings/preview-policy")
      return json({
        queue_limit: cases.size ? 2 : 8,
        deferred_model_previews: true,
        automatic_max_bytes: 16777216,
        automatic_memory_bytes: 134217728,
        automatic_max_triangles: 100000,
        automatic_timeout_seconds: 10,
        automatic_3mf_expanded_bytes: 64 * 1024 ** 2,
        automatic_3mf_entries: 256,
        detail_max_bytes: 64 * 1024 ** 2,
        detail_max_triangles: 500000,
        detail_3mf_expanded_bytes: 256 * 1024 ** 2,
        detail_3mf_entries: 1000,
        detail_memory_bytes: 256 * 1024 ** 2,
        detail_timeout_seconds: 30,
      });
    const id = p.split("/")[3];
    if (cases.has(id)) {
      const item = cases.get(id);
      if (p.endsWith("/preview-state")) {
        const data = req.postDataJSON();
        assert.equal(data.revision_id, item.asset.current_revision_id);
        return json(Object.assign(item.asset, { preview_status: data.status, preview_reason: data.reason }));
      }
      if (p.startsWith("/api/file/")) {
        order.push(id);
        if (id === "small") await smallStarted;
        return route.fulfill({ body: item.source, contentType: "application/octet-stream" });
      }
      if (p.endsWith("/thumbnail-generated")) {
        assert(req.postDataBuffer().includes(item.asset.current_revision_id));
        return json(
          Object.assign(item.asset, {
            preview_status: "ready",
            preview_reason: null,
            preview_source: "generated_mesh_v2",
            thumb_url: "/saved/" + id,
          }),
        );
      }
      if (p.startsWith("/api/saved/")) return route.fulfill({ body: png, contentType: "image/png" });
      if (p.endsWith("/machines")) return json({ associations: [], asset_id: id });
    }
    if (p === "/api/file/shaft.stl") {
      loads++;
      return route.fulfill({ body: model, contentType: "model/stl" });
    }
    if (p === "/api/file/dense.stl") {
      loads++;
      return route.fulfill({ body: dense, contentType: "model/stl" });
    }
    if (p === "/api/asset/shaft/preview-state") {
      if (req.postDataJSON().status !== "pending") errors.push(req.postDataJSON());
      return json(asset);
    }
    if (p === "/api/asset/shaft/thumbnail-generated") {
      saves++;
      if (!req.postDataBuffer().includes("mesh-v2") || !req.postDataBuffer().includes("revision_id"))
        errors.push("unversioned thumbnail");
      Object.assign(asset, {
        preview_status: "ready",
        thumb_url: "/saved",
        preview_source: "generated_mesh_v2",
      });
      return json(asset);
    }
    if (p === "/api/saved") return route.fulfill({ body: png || placeholder, contentType: "image/png" });
    if (p === "/api/old" || p === "/api/embedded")
      return route.fulfill({ body: placeholder, contentType: "image/png" });
    errors.push(p);
    return route.abort();
  });
  try {
    // Playwright's WebKit interception excludes uploaded file bytes.
    await page.addInitScript(() => {
      const set = FormData.prototype.set;
      FormData.prototype.set = function (...args) {
        if (args[0] === "file") window.meshImage = args[1];
        return set.apply(this, args);
      };
    });
    await page.goto(origin + "/?library&automatic");
    const saved = page.locator('img[src$="/api/saved"]');
    await saved.waitFor();
    const data = await page.evaluate(async () => {
      const image = new Image();
      image.src = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(window.meshImage);
      });
      await image.decode();
      const c = document.createElement("canvas");
      const w = (c.width = image.width),
        h = (c.height = image.height),
        ctx = c.getContext("2d");
      ctx.drawImage(image, 0, 0);
      const bytes = ctx.getImageData(w * 0.42, h * 0.42, w * 0.16, h * 0.16).data;
      let transparent = 0;
      for (let i = 3; i < bytes.length; i += 4) if (bytes[i] !== 255) transparent++;
      ctx.globalCompositeOperation = "destination-over";
      ctx.fillStyle = "#f8fafc";
      ctx.fillRect(0, 0, w, h);
      return { w, h, transparent, png: c.toDataURL().split(",")[1] };
    });
    png = Buffer.from(data.png, "base64");
    if (process.env.MV_RENDER) fs.writeFileSync(process.env.MV_RENDER + "-" + engine + ".png", png);
    console.log(engine, data.w, data.h, "non-opaque interior pixels", data.transparent);
    assert.equal(data.transparent, 0);
    assert(data.w <= 512 && data.h <= 512);
    assert.equal(loads, 1);
    assert.equal(saves, 1);
    Object.assign(asset, { thumb_url: "/old", preview_source: "generated" });
    await page.reload();
    await saved.waitFor();
    assert.equal(loads, 2);
    assert.equal(saves, 2);
    await page.reload();
    await saved.waitFor();
    await page.locator('img[src$="/api/embedded"]').waitFor();
    assert.equal(loads, 2, "warm cache did not download the model");
    Object.assign(asset, { thumb_url: "/old", preview_source: "generated" });
    await page.goto(origin + "/?library");
    await page.locator('img[src$="/api/old"]').waitFor();
    assert.equal(loads, 2, "on-demand respects the old cache");
    await page.getByRole("button", { name: "Refresh preview" }).click();
    await saved.waitFor();
    assert.equal(loads, 3);
    assert.equal(saves, 3);
    Object.assign(asset, {
      url: "/file/dense.stl",
      filename: "dense.stl",
      size: dense.length,
      current_revision_id: "dense",
      thumb_url: null,
      preview_status: "pending",
      preview_source: null,
    });
    const elapsed = Date.now();
    await page.goto(origin + "/?library&automatic");
    await saved.waitFor();
    assert.equal(loads, 4);
    assert.equal(saves, 4);
    console.log(engine, "100,000 triangles in", Date.now() - elapsed, "ms including page load");
    const add = (id, filename, source, reason, size = source.length) => {
      cases.set(id, {
        source,
        asset: {
          ...asset,
          id,
          filename,
          name: filename,
          size,
          current_revision_id: "rev-" + id,
          url: "/file/" + id,
          thumb_url: null,
          preview_source: null,
          preview_status: reason ? "skipped_policy" : "pending",
          preview_reason: reason,
        },
      });
    };
    add("big", "A-large.stl", large, "file_too_large");
    add("paused", "B-paused.3mf", assembly, "too_many_triangles");
    add("small", "C-small.stl", shaft(6));
    add("medium", "D-medium.stl", model);
    add("compressed", "E-new.3mf", assembly);
    add("limit", "F-limit.stl", Buffer.alloc(0), "file_too_large", 65 * 1024 ** 2);
    const tooDense = Buffer.alloc(84 + 500001 * 50);
    tooDense.writeUInt32LE(500001, 80);
    add("over", "G-over.stl", tooDense, "too_many_triangles");
    add("corrupt", "H-corrupt.obj", Buffer.from("f abc invalid 3\n"));
    await page.setViewportSize({ width: 1780, height: 1100 });
    const tile = (id) => page.locator('[data-asset-id="' + id + '"]');
    await page.goto(origin + "/?library");
    await tile("big").getByText("Generate preview").waitFor();
    await page.goto(origin + "/?library&disabled");
    await tile("big").getByText("Preview generation disabled").waitFor();
    assert.deepEqual(order, []);
    await page.goto(origin + "/?library&automatic");
    await tile("big").getByText("Large preview queued").waitFor();
    await tile("small").getByText("Generating preview...").waitFor();
    releaseSmall();
    await tile("limit").getByText("Preview limit reached").waitFor();
    for (const id of ["small", "medium", "compressed", "paused", "big"]) {
      await tile(id)
        .locator('img[src$="/saved/' + id + '"]')
        .waitFor({ timeout: 30000 });
    }
    assert.deepEqual(order.slice(0, 4), ["corrupt", "compressed", "small", "medium"]);
    await tile("over").getByText("Preview limit reached").waitFor();
    await tile("corrupt").getByText("Preview unavailable").waitFor();
    assert.equal(order.at(-1), "over");
    assert.equal(order.at(-2), "big");
    assert.equal(order.filter((id) => id === "paused").length, 1);
    assert.equal(order.filter((id) => id === "compressed").length, 2);
    assert.equal(order.length, 8);
    assert.equal(cases.get("over").asset.preview_reason, "deferred_too_many_triangles");
    assert.equal(cases.get("corrupt").asset.preview_reason, "malformed_obj");
    assert.equal(cases.get("limit").asset.preview_reason, "deferred_file_too_large");
    await page.reload();
    await tile("big").locator('img[src$="/saved/big"]').waitFor();
    await tile("limit").getByText("Preview limit reached").waitFor();
    await tile("over").getByText("Preview limit reached").waitFor();
    await tile("corrupt").getByText("Preview unavailable").waitFor();
    assert.equal(order.length, 8);
    console.log(engine, "deferred STL and 3MF ordering, cache and final ceiling passed", order);
    assert.deepEqual(errors, []);
  } catch (e) {
    console.error({ engine, errors, loads, screen: (await page.locator("body").innerText()).slice(0, 370) });
    throw e;
  } finally {
    releaseSmall();
    await page.close();
  }
}
(async () => {
  for (const [engine, type] of Object.entries({ chromium, firefox, webkit })) {
    if (process.env.MV_ENGINE && engine !== process.env.MV_ENGINE) continue;
    const browser = await type.launch({ headless: true });
    try {
      await run(browser, engine);
    } finally {
      await browser.close();
    }
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
