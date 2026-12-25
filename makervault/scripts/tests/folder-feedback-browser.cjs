// Exercise the production sidebar with local data. Never contact a vault.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const { chromium, firefox, webkit } = createRequire(process.env.MV_DRIVER || "/deps/package.json")(
  "playwright-core",
);
const site = process.env.MV_SITE || "/fixtures/site";
const origin = "https://tree.example.test";

async function run(browser, engine) {
  const page = await browser.newPage({ viewport: { width: 1150, height: 960 } });
  page.setDefaultTimeout(6000);
  const errors = [],
    moves = [],
    uploads = [];
  let failNext = false;
  const folder = (id, name, parent_id = null) => ({ id, name, parent_id, tags: ["keep"] });
  const rows = [
    folder("m", "m27-linker"),
    folder("child", "parts", "m"),
    folder("r", "raven-fpv-case"),
    folder("v", "Veylaxis Projects"),
    folder("p", "Prototypes", "v"),
    folder("s", "Spare", "p"),
  ];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("dialog", (d) => {
    errors.push(d.message());
    return d.dismiss();
  });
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
    if (p === "/api/projects")
      return route.fulfill({ json: [{ id: "sample", name: "Sample workspace", member_count: 2 }] });
    if (p === "/api/folders") return route.fulfill({ json: rows });
    if (p === "/api/upload") {
      uploads.push(req.postDataBuffer());
      return route.fulfill({ json: { id: "upload" } });
    }
    if (p.startsWith("/api/folder/") && req.method() === "PATCH") {
      const id = p.split("/").pop(),
        body = req.postDataJSON();
      moves.push({ id, ...body });
      if (failNext) {
        failNext = false;
        return route.fulfill({ status: 409, json: { detail: "Folder already moved." } });
      }
      const source = rows.find((row) => row.id === id);
      if (!source || body.expected_parent_id !== source.parent_id) {
        errors.push("wrong source");
        return route.fulfill({ status: 409, json: {} });
      }
      source.parent_id = body.parent_id;
      return route.fulfill({ json: source });
    }
    errors.push(p);
    return route.abort();
  });

  const label = (name) => page.getByTitle(name, { exact: true });
  const row = (name) => label(name).locator("..");
  const nav = page.getByRole("navigation", { name: "Library folders" });
  const root = nav.locator(".sidebar-all-items");
  const actions = (name) => page.getByLabel("Actions for " + name, { exact: true });
  const openMove = async (name) => {
    await actions(name).click();
    await page.getByRole("button", { name: "Move folder…", exact: true }).click();
    return page.getByRole("dialog", { name: "Move folder" });
  };
  const m = "m27-linker",
    v = "Veylaxis Projects",
    r = "raven-fpv-case";
  try {
    await page.goto(origin + "/?sidebar");
    await label("Sample workspace").waitFor();
    await label(m + " / parts").waitFor();
    await label(m).click();
    await row(v).getByLabel("Collapse").click();
    await label(m).dragTo(label(v));
    await label(v + " / " + m).waitFor();
    assert.equal(await label(v + " / " + m).getAttribute("aria-current"), "page");
    await label(v + " / " + m + " / parts").waitFor();
    assert.deepEqual(moves, [{ id: "m", parent_id: "v", expected_parent_id: null }]);
    assert.equal(uploads.length, 0);
    await label(v).dragTo(label(v + " / " + m + " / parts"));
    await label(v + " / " + m).dragTo(label(v));
    await label(r).dragTo(root);
    assert.equal(moves.length, 1, "descendant, existing parent and root no-ops");
    await label(v + " / " + m).dragTo(root);
    await label(m).waitFor();
    assert.deepEqual(moves.at(-1), { id: "m", expected_parent_id: "v", parent_id: null });

    // Hover over a collapsed branch and drop into the newly visible subfolder.
    const prototype = v + " / Prototypes";
    const source = await label(r).boundingBox();
    const target = await label(prototype).boundingBox();
    await page.mouse.move(source.x + 20, source.y + 10);
    await page.mouse.down();
    await page.mouse.move(target.x + 20, target.y + 10, { steps: 12 });
    await page.mouse.move(target.x + 21, target.y + 10);
    await label(prototype + " / Spare").waitFor();
    assert(await row(prototype).evaluate((el) => el.classList.contains("is-drop-target")));
    const nested = await label(prototype + " / Spare").boundingBox();
    await page.mouse.move(nested.x + 20, nested.y + 10, { steps: 8 });
    await page.mouse.up();
    await label(prototype + " / Spare / " + r).waitFor();
    assert.equal(moves.length, 3);

    await page.setViewportSize({ width: 390, height: 844 });
    const dialog = await openMove(m);
    const choices = dialog.getByLabel("Destination folder");
    assert.equal(await choices.locator("option[value=child], option[value=m]").count(), 0);
    await dialog.getByLabel("Search destinations").fill("veylaxis");
    await choices.selectOption("v");
    failNext = true;
    await dialog.getByRole("button", { name: "Move folder" }).click();
    await dialog.getByText("Folder already moved.").waitFor();
    await label(m).waitFor();
    await dialog.getByRole("button", { name: "Move folder" }).click();
    await dialog.waitFor({ state: "detached" });
    await label(v + " / " + m).waitFor();
    assert.equal(moves.length, 5);

    // A synthetic FileList-only drop still follows the upload path.
    await row(v).evaluate((element) => {
      const transfer = new DataTransfer();
      transfer.items.add(new File(["notes"], "notes.txt"));
      for (const type of ["dragover", "drop"]) {
        const event = new Event(type, { bubbles: true, cancelable: true });
        Object.defineProperty(event, "dataTransfer", {
          value: { types: ["Files"], items: [], files: transfer.files },
        });
        element.dispatchEvent(event);
      }
    });
    await page.waitForFunction(() => document.querySelector(".sidebar-navigation .sidebar-tree-label").draggable);
    assert.equal(uploads.length, 1);
    assert(uploads[0].includes('name="folder_id"\r\n\r\nv'));
    assert.equal(moves.length, 5);
    await page.goto(origin + "/?sidebar&viewer");
    await label(v + " / " + m).waitFor();
    assert.equal(await nav.locator('[draggable="true"]').count(), 0);
    await actions(v).click();
    await page.getByRole("button", { name: "Download ZIP" }).waitFor();
    assert.equal(await page.getByText("Move folder…").count(), 0);

    // A long tree needs to scroll while the source is still held.
    for (let i = 0; i < 126; i++) rows.push(folder("row" + i, "Project " + String(i).padStart(3, "0")));
    await page.goto(origin + "/?sidebar");
    await label("Sample workspace").waitFor();
    await label("Project 000").waitFor();
    await nav.getByText("132", { exact: true }).waitFor();
    const start = await label("Project 000").boundingBox();
    const bounds = await nav.boundingBox();
    const x = start.x + 28,
      edge = bounds.y + bounds.height - 14;
    await page.mouse.move(x, start.y + 10);
    await page.mouse.down();
    await page.mouse.move(x, edge, { steps: 8 });
    await page.mouse.move(x + 1, edge);
    await page.waitForFunction(() => document.querySelector(".sidebar-navigation").scrollTop > 320);
    await page.mouse.move(x, bounds.y + bounds.height / 2);
    await page.waitForFunction(() => {
      const nav = document.querySelector(".sidebar-navigation");
      return new Promise((resolve) => {
        const before = nav.scrollTop;
        setTimeout(() => resolve(nav.scrollTop === before), 80);
      });
    });
    const destination = await nav.evaluate((nav) => {
      const rect = nav.getBoundingClientRect();
      const label = [...nav.querySelectorAll(".sidebar-tree-label")].find(
        (el) => el.getBoundingClientRect().top > rect.top + 60,
      );
      return label.title;
    });
    const end = await label(destination).boundingBox();
    await page.mouse.move(end.x + 32, end.y + 12, { steps: 6 });
    await page.mouse.move(end.x + 33, end.y + 12);
    await row(destination).locator('xpath=self::*[contains(@class, "is-drop-target")]').waitFor();
    await page.mouse.up();
    await label(destination + " / Project 000").waitFor();
    assert.equal(moves.length, 6);
    assert.deepEqual(errors, []);
    console.log(engine, "sidebar moves, hover, root, menu, upload, viewer and 132-folder scroll checks passed");
  } catch (err) {
    console.error({
      engine,
      errors,
      moves,
      uploads: uploads.length,
      scroll: await nav.evaluate((n) => n.scrollTop),
      text: (await page.locator("body").innerText()).slice(0, 250),
    });
    throw err;
  } finally {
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
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
