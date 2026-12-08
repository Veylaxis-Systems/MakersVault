// Build web/tests/password-change-fixture with Vite, mount the output at
// /fixtures/site and the organization benchmark dependencies at /deps, then run
// in the pinned Playwright image. All requests are intercepted; no live vault.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium, firefox, webkit} = createRequire('/deps/package.json')('playwright-core');
const ORIGIN = 'https://password-fixture.example.test';
const currentPassword = 'synthetic current password';
const newPassword = '  synthetic café password 42  ';

async function check(browser, engine, viewport) {
  const context = await browser.newContext({viewport});
  const page = await context.newPage();
  page.setDefaultTimeout(7000);
  const requests = [], errors = [], unexpected = [];
  let releaseReauthentication, rejectReauthentication = false;
  const holdReauthentication = new Promise(resolve => { releaseReauthentication = resolve; });
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== ORIGIN) { unexpected.push(url.origin); return route.abort(); }
    const respond = (body, status = 200) => route.fulfill({status, contentType: 'application/json', body: JSON.stringify(body)});
    if (url.pathname.startsWith('/api/')) {
      requests.push(url.pathname);
      assert.equal(req.method(), 'POST');
      assert(req.headers()['x-csrf-token']);
      assert(!req.headers().authorization);
      if (url.pathname === '/api/session/reauthenticate') {
        assert.deepEqual(req.postDataJSON(), {password: currentPassword});
        await holdReauthentication;
        return rejectReauthentication
          ? respond({detail: 'Current password was not accepted.'}, 403)
          : respond({mfa_required: false, reauthenticated_at: 1});
      }
      if (url.pathname === '/api/account/password') {
        assert.deepEqual(req.postDataJSON(), {new_password: newPassword});
        return respond({authenticated: true, mfa_enabled: false, role: 'administrator', permissions: [],
          password_change_required: false, csrf_token: 'synthetic-rotated-csrf', expires_in: 3600, absolute_expires_at: 9999999999});
      }
      unexpected.push(url.pathname);
      return respond({detail: 'Unexpected fixture route'}, 404);
    }
    const relative = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
    const target = path.resolve('/fixtures/site', relative);
    if (!target.startsWith('/fixtures/site/') || !fs.existsSync(target)) {
      unexpected.push(url.pathname); return route.abort();
    }
    return route.fulfill({path: target,
      contentType: relative.endsWith('.js') ? 'text/javascript' : relative.endsWith('.css') ? 'text/css' : 'text/html'});
  });

  try {
    await page.goto(ORIGIN);
    await page.getByRole('heading', {name: 'Choose a new password'}).waitFor();
    const labels = ['Current password', 'New password', 'Confirm new password'];
    const inputs = labels.map(label => page.getByLabel(label, {exact: true}));
    const [current, password, confirmation] = inputs;
    const status = page.locator('p[role="status"]');
    const submit = page.getByRole('button', {name: 'Change password', exact: true});
    assert.equal(await status.textContent(), '');
    assert(await submit.isDisabled());
    for (const input of inputs) assert.equal(await input.getAttribute('type'), 'password');
    assert.equal(await current.getAttribute('autocomplete'), 'current-password');
    assert.equal(await password.getAttribute('autocomplete'), 'new-password');

    await current.fill(currentPassword);
    await password.fill(newPassword);
    await confirmation.fill(newPassword.trim());
    assert.equal(await status.textContent(), 'Passwords do not match yet.');
    assert.equal(await confirmation.getAttribute('aria-invalid'), 'true');
    assert.equal(await confirmation.getAttribute('aria-describedby'), await status.getAttribute('id'));
    assert(await submit.isDisabled());
    // A programmatically dispatched submit must also reject a mismatch.
    await page.locator('form').dispatchEvent('submit');
    assert.deepEqual(requests, []);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (engine === 'chromium' && viewport.width === 390 && fs.existsSync('/evidence')) {
      await page.screenshot({path: '/evidence/password-mismatch-mobile.png'});
    }

    await confirmation.fill(newPassword);
    assert.equal(await status.textContent(), 'Passwords match.');
    assert.equal(await confirmation.getAttribute('aria-invalid'), null);
    assert(await submit.isEnabled());
    await password.fill(newPassword + 'x');
    assert.equal(await status.textContent(), 'Passwords do not match yet.');
    assert(await submit.isDisabled());
    await confirmation.fill('');
    assert.equal(await status.textContent(), '');
    assert.equal(await confirmation.getAttribute('aria-invalid'), null);
    await password.fill('short'); await confirmation.fill('short');
    assert.equal(await status.textContent(), 'Passwords match.');
    assert(await submit.isDisabled());
    await password.fill(newPassword); await confirmation.fill(newPassword);

    for (const [index, label] of labels.entries()) {
      const show = page.getByRole('button', {name: `Show ${label.toLowerCase()}`, exact: true});
      assert.equal(await show.getAttribute('type'), 'button');
      assert.equal(await show.getAttribute('aria-controls'), await inputs[index].getAttribute('id'));
      await show.focus(); await page.keyboard.press('Space');
      assert.equal(await inputs[index].getAttribute('type'), 'text');
      assert.equal(await inputs[index].inputValue(), index === 0 ? currentPassword : newPassword);
      for (let other = 0; other < inputs.length; other++) {
        if (other !== index) assert.equal(await inputs[other].getAttribute('type'), 'password');
      }
      await page.getByRole('button', {name: `Hide ${label.toLowerCase()}`, exact: true}).press('Enter');
      assert.equal(await inputs[index].getAttribute('type'), 'password');
    }
    assert.deepEqual(requests, []); // Keyboard visibility toggles never submit.
    assert.deepEqual(await page.evaluate(() => [localStorage.length, sessionStorage.length]), [0, 0]);
    for (const label of labels) await page.getByRole('button', {name: `Show ${label.toLowerCase()}`, exact: true}).click();
    await submit.click();
    await page.getByRole('button', {name: 'Changing…', exact: true}).waitFor();
    assert(await page.getByRole('button', {name: 'Changing…', exact: true}).isDisabled());
    await page.locator('form').dispatchEvent('submit');
    assert.deepEqual(requests, ['/api/session/reauthenticate']);
    releaseReauthentication();
    await page.waitForFunction(() => document.querySelector('[aria-label="Successful changes"]').textContent === '1');
    assert.deepEqual(requests, ['/api/session/reauthenticate', '/api/account/password']);
    for (const input of inputs) {
      assert.equal(await input.inputValue(), '');
      assert.equal(await input.getAttribute('type'), 'password');
    }
    assert.equal(await status.textContent(), '');

    rejectReauthentication = true;
    await current.fill(currentPassword); await password.fill(newPassword); await confirmation.fill(newPassword);
    await submit.click();
    await page.getByText('Current password was not accepted.', {exact: true}).waitFor();
    assert(await submit.isEnabled());
    assert.equal(await password.inputValue(), newPassword);
    assert.equal(requests.filter(route => route === '/api/account/password').length, 1);
    await page.getByRole('button', {name: 'Sign out', exact: true}).click();
    assert.equal(await page.getByLabel('Cancellations', {exact: true}).textContent(), '1');

    await page.goto(ORIGIN + '/?optional=1');
    await page.getByRole('heading', {name: 'Change password', exact: true}).waitFor();
    await page.getByRole('button', {name: 'Cancel', exact: true}).click();
    assert.equal(await page.getByLabel('Cancellations', {exact: true}).textContent(), '1');
    assert.deepEqual(errors, []); assert.deepEqual(unexpected, []);
    return {engine, viewport, status: 'passed'};
  } finally {
    releaseReauthentication();
    await context.close();
  }
}

(async () => {
  const results = [];
  for (const [engine, launcher] of Object.entries({chromium, firefox, webkit})) {
    console.log(`Checking ${engine} password form`);
    const browser = await launcher.launch({headless: true, timeout: 20000});
    try {
      for (const viewport of [{width: 1024, height: 768}, {width: 390, height: 844}]) {
        results.push(await check(browser, engine, viewport));
      }
    } finally { await browser.close(); }
  }
  console.log(JSON.stringify({scope: 'Synthetic password-change UI; no live account or network', results}, null, 2));
})().catch(error => { console.error(error); process.exitCode = 1; });
