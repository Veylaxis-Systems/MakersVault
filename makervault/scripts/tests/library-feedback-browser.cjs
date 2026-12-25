// Network-isolated production grid and drawing worker with deterministic page delays.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const { chromium, firefox, webkit } = createRequire(process.env.MV_DRIVER || "/deps/package.json")(
  "playwright-core",
);
const site = process.env.MV_SITE || "/fixtures/site";
const origin = "https://library.example.test";
const pcb = '(kicad_pcb (gr_rect (start 0 0)(end 20 12)(layer "Edge.Cuts")) (via(at 3 3)(size 2)(drill 1)))';
const sch = '(kicad_sch (wire(pts(xy 0 0)(xy 15 5))) (label "USB" (at 2 1)))';
const demo = process.env.MV_KICAD_DEMO;
const drawings = demo ? ["pcb", "sch"].map((ext) => fs.readFileSync(demo + ".kicad_" + ext)) : [pcb, sch];
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function run(engine, browser, width) {
  const page = await browser.newPage({ viewport: { width, height: 800 } });
  page.setDefaultTimeout(9000);
  const errors = [],
    pages = [],
    requests = [],
    uploads = [];
  let tries = 0,
    saved = false,
    handoffs = 0,
    release;
  const slow = new Promise((resolve) => {
    release = resolve;
  });
  const entries = Array.from({ length: 75 }, (_, i) => ({
    id: String(i),
    filename: i ? "x" + i + ".txt" : "flight.zip",
    name: "Part " + i,
    size: 200,
    preview_status: i ? "skipped_policy" : "pending",
    current_revision_id: "rev",
    mime: i ? "text/plain" : "application/vnd.kicad.project+zip",
    url: "/file/" + i,
    tags: [],
    supporting_file_count: 0,
  }));
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("dialog", (d) => {
    if (d.type() !== "confirm") errors.push(d.message());
    return d.dismiss();
  });
  await page.route("**/*", async (route) => {
    const req = route.request(),
      u = new URL(req.url()),
      p = u.pathname;
    const reply = (obj, status = 200, headers = {}) =>
      route.fulfill({ status, headers, contentType: "application/json", body: JSON.stringify(obj) });
    if (u.origin !== origin) {
      errors.push(u.origin);
      return route.abort();
    }
    if (!p.startsWith("/api/")) {
      const target = path.resolve(site, p === "/" ? "index.html" : p.slice(1));
      if (!target.startsWith(site + "/") || !fs.existsSync(target)) return route.abort();
      return route.fulfill({
        path: target,
        contentType: p.endsWith(".js") ? "text/javascript" : p.endsWith(".css") ? "text/css" : "text/html",
      });
    }
    if (["/api/tags", "/api/folders", "/api/machines"].includes(p)) return reply([]);
    if (p === "/api/upload") {
      uploads.push(req.postDataBuffer());
      return reply(entries[0]);
    }
    if (p === "/api/asset/0/machines") return reply({ associations: [], asset_id: "0" });
    if (p === "/api/assets") {
      const offset = Number(u.searchParams.get("offset")),
        limit = Number(u.searchParams.get("limit"));
      const q = u.searchParams.get("q");
      pages.push([offset, q]);
      if (q) return reply([entries[70]]);
      if (offset === limit && !tries++) return reply({}, 503);
      if (offset === limit * 2) await slow;
      return reply(entries.slice(offset, offset + limit), 200, {
        "X-Has-More": String(offset + limit < entries.length),
      });
    }
    if (p === "/api/settings/preview-policy")
      return reply({
        queue_limit: 8,
        automatic_max_bytes: 16777216,
        automatic_memory_bytes: 134217728,
        automatic_max_triangles: 100000,
        automatic_timeout_seconds: 10,
        detail_max_bytes: 67108864,
        detail_memory_bytes: 268435456,
        detail_max_triangles: 500000,
        detail_timeout_seconds: 30,
      });
    if (p === "/api/asset/0/revisions/rev/kicad") {
      if (!u.searchParams.has("drawing"))
        return reply({ drawings: ["flight.kicad_pcb", "power.kicad_sch"], project: "flight.kicad_pro", files: 4 });
      const id = Number(u.searchParams.get("drawing"));
      requests.push(id);
      return route.fulfill({ body: drawings[id], contentType: "application/octet-stream" });
    }
    if (p === "/api/asset/0/thumbnail-generated") {
      assert(req.postDataBuffer().includes("revision_id"));
      saved = true;
      // Emulate the server cache with a small valid image.
      return reply({ ...entries[0], thumb_url: "/cached", preview_status: "ready" });
    }
    if (p === "/api/cached")
      return route.fulfill({
        contentType: "image/png",
        body: Buffer.from(
          "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
          "base64",
        ),
      });
    if (p.endsWith("/handoff")) {
      handoffs++;
      return reply({}, 400);
    }
    errors.push(p);
    return reply({}, 500);
  });
  try {
    await page.goto(origin + "/?library&automatic");
    await page.locator('img[src$="/api/cached"]').waitFor();
    assert(saved);
    assert.deepEqual(requests, [0]);
    await page.getByText("Open in KiCad", { exact: true }).click();
    assert.equal(handoffs, 0, "cancelled handoff");
    await page.getByText("View drawings").click();
    const image = page.locator('canvas[aria-label*="KiCad preview"]');
    await image.waitFor();
    // Compare a small snapshot without serializing a 2400x1800 PNG on each poll.
    await page.evaluate(() => {
      const sample = document.createElement("canvas");
      sample.width = 240;
      sample.height = 180;
      const ctx = sample.getContext("2d");
      window.boardSnapshot = () => {
        const canvas = document.querySelector('canvas[aria-label*="KiCad preview"]');
        if (!canvas?.offsetWidth || canvas.width !== 2400) return null;
        ctx.drawImage(canvas, 0, 0, sample.width, sample.height);
        return sample.toDataURL();
      };
    });
    const front = await page.evaluate(() => window.boardSnapshot());
    assert(front);
    const viaSides = () =>
      image.evaluate((c) => {
        const ctx = c.getContext("2d");
        // The off-center via in the synthetic PCB has a pale green annulus.
        return [0.227, 0.773].map((x) => ctx.getImageData(c.width * x, c.height * 0.325, 1, 1).data[1] > 160);
      });
    if (!demo) assert.deepEqual(await viaSides(), [true, false]);
    await page.getByRole("button", { name: "Back", exact: true }).click();
    await page.waitForFunction(
      (src) => {
        const back = window.boardSnapshot();
        return back && back !== src;
      },
      front,
      { polling: 150 },
    );
    if (!demo) assert.deepEqual(await viaSides(), [false, true]);
    if (demo && width > 500 && engine === "chromium") await image.screenshot({ path: "/tmp/mv-kicad-board.png" });
    await page.getByLabel("KiCad drawing").selectOption("1");
    await page.locator('canvas[aria-label*="power.kicad_sch"]').waitFor();
    assert(
      await image.evaluate((c) => c.width === 2400 && c.getContext("2d").getImageData(0, 0, 1, 1).data[3] === 255),
    );
    if (demo && width > 500 && engine === "chromium") await image.screenshot({ path: "/tmp/mv-kicad-sheet.png" });
    assert.deepEqual(requests, [0, 0, 0, 1]);
    await page.getByRole("button", { name: "Close", exact: true }).first().click();
    const search = page.getByPlaceholder("Search title, filename, notes...");
    await page.getByLabel("Select Part 0", { exact: true }).check();
    await search.fill("unsubmitted");
    assert.equal(pages.length, 1);
    const end = page.locator("[data-library-end]");
    await end.scrollIntoViewIfNeeded();
    const retry = page.getByRole("button", { name: "Retry", exact: true });
    await retry.waitFor();
    await wait(200);
    assert.equal(pages.length, 2, "failure cannot trigger a retry loop");
    await retry.click();
    const limit = pages[1][0];
    await page.locator('[data-asset-id="' + limit + '"]').waitFor({ state: "attached" });
    assert.deepEqual(pages, [
      [0, null],
      [limit, null],
      [limit, null],
    ]);
    assert(await page.getByLabel("Select Part 0", { exact: true }).isChecked());
    await end.scrollIntoViewIfNeeded();
    await page.getByText("Loading more items…").waitFor();
    await search.fill("filtered");
    await search.press("Enter");
    await page.locator('[data-asset-id="70"]').waitFor();
    release();
    await wait(250);
    assert.equal(await page.locator("[data-asset-id]").count(), 1, "stale page discarded");
    assert.equal(await end.count(), 0);
    // WebKit omits file contents from intercepted multipart requests. Inspect
    // the actual File object handed to FormData in all engines.
    await page.evaluate(() => {
      const set = FormData.prototype.set;
      FormData.prototype.set = function (...args) {
        if (args[0] === "file") window.archiveFile = args[1];
        return set.apply(this, args);
      };
    });
    await page.locator('input[accept*=".kicad_pro"]').setInputFiles([
      { name: "fc.kicad_pro", mimeType: "application/json", buffer: Buffer.from("{}") },
      { name: "fc.kicad_pcb", mimeType: "text/plain", buffer: Buffer.from(drawings[0]) },
      { name: "fc.kicad_sch", mimeType: "text/plain", buffer: Buffer.from(drawings[1]) },
    ]);
    await Promise.all([
      page.waitForResponse(origin + "/api/upload"),
      page.getByRole("button", { name: "Archive as one project" }).click(),
    ]);
    assert.equal(uploads.length, 1);
    const body = uploads[0];
    assert(body.includes('filename="fc.zip"'));
    const archive = Buffer.from(
      await page.evaluate(async () => {
        const reader = new FileReader();
        return new Promise((resolve, reject) => {
          reader.onload = () => resolve(reader.result.split(",")[1]);
          reader.onerror = () => reject(reader.error);
          reader.readAsDataURL(window.archiveFile);
        });
      }),
      "base64",
    );
    assert.equal(archive.indexOf("PK\x03\x04"), 0);
    assert.equal(archive.lastIndexOf("PK\x05\x06"), archive.length - 22);
    for (const ext of ["pro", "pcb", "sch"]) assert(archive.includes("fc.kicad_" + ext));
    if (demo && process.env.MV_CAPTURE_ZIP && engine === "chromium" && width > 500)
      fs.writeFileSync(process.env.MV_CAPTURE_ZIP, archive);
    assert.deepEqual(errors, []);
    console.log(engine, width, "KiCad and library pagination passed");
  } catch (e) {
    console.error({
      engine,
      width,
      pages,
      requests,
      errors,
      images: await page
        .locator("img")
        .evaluateAll((nodes) => nodes.map((n) => [n.alt, n.naturalWidth, n.complete])),
      screen: (await page.locator("body").innerText()).slice(0, 350),
    });
    throw e;
  } finally {
    release();
    await page.close();
  }
}

(async () => {
  for (const [engine, type] of Object.entries({ chromium, firefox, webkit })) {
    if (process.env.MV_ENGINE && engine !== process.env.MV_ENGINE) continue;
    const browser = await type.launch({ headless: true });
    try {
      for (const width of [1360, 390]) await run(engine, browser, width);
    } finally {
      await browser.close();
    }
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
