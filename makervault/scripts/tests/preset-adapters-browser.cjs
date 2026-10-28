// Isolated browser/container fixtures only: no native UI, real profiles or vault.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const crypto = require('node:crypto');
const {spawn} = require('node:child_process');
const {createRequire} = require('node:module');
const {chromium, firefox, webkit} = createRequire('/deps/package.json')('playwright-core');
const hash = b => crypto.createHash('sha256').update(b).digest('hex');
async function bounded(promise, ms) {
  let timer;
  try { return await Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(Error('fixture deadline')), ms); })]); }
  finally { clearTimeout(timer); }
}
async function fixture(adapter) {
  const child = spawn('/fixtures/consent-http-fixture', ['--local-' + adapter + '-fixture'], {stdio:['pipe','pipe','pipe'],env:{}});
  let resolveReady, pending = '', stderr = '';
  const records = [], ready = new Promise(resolve => { resolveReady = resolve; });
  const ended = new Promise((resolve,reject) => { child.once('close',(code,signal)=>resolve({code,signal})); child.once('error',reject); });
  child.stdout.on('data', chunk => {
    pending += chunk.toString();
    if (pending.length > 8192) { child.kill('SIGKILL'); return; }
    let index;
    while ((index = pending.indexOf('\n')) !== -1) {
      const line = pending.slice(0,index); pending = pending.slice(index+1);
      try { const record=JSON.parse(line); records.push(record); if(record.Kind==='ready')resolveReady(record); }
      catch { child.kill('SIGKILL'); }
    }
  });
  child.stderr.on('data', chunk => { stderr += chunk.toString().slice(0,4096-stderr.length); });
  child.stdin.on('error',()=>{});
  try {
    const record = await bounded(ready,4000);
    assert.match(record.URL,/^http:\/\/127\.0\.0\.1:\d+\/preset-preview\/[a-f0-9]{64}$/);
    return {url:record.URL,async stop(consume=false){
      child.stdin.end(consume?'t':'');
      let result;
      try {result=await bounded(ended,4000);}
      finally {if(child.exitCode===null&&child.signalCode===null){child.kill('SIGKILL');await ended;}}
      assert.deepEqual(result,{code:0,signal:null});assert.equal(stderr,'');assert.equal(pending,'');assert.equal(records.length,2);
      assert.equal(records[1].Kind,'closed');await assert.rejects(fetch(record.URL,{signal:AbortSignal.timeout(1000)}));
      return records[1];
    }};
  } catch(error) { child.kill('SIGKILL');await ended;throw error; }
}
async function submit(page,name) {
  const [response] = await Promise.all([page.waitForNavigation({waitUntil:'load'}),page.getByRole('button',{name,exact:true}).click()]);
  assert.equal(response.status(),200);
}
(async()=>{
  const results=[];
  for(const [engine,launcher] of Object.entries({chromium,firefox,webkit})) {
    const browser=await launcher.launch({headless:true});
    try {
      for(const viewport of [{width:1024,height:768},{width:390,height:844}]) for(const adapter of ['orca','prusa']) {
        const local=await fixture(adapter),page=await browser.newPage({viewport});let stopped=false,stages=0;
        page.setDefaultTimeout(5000);
        const foreign=[],errors=[];
        page.on('pageerror',()=>errors.push('pageerror'));
        page.on('request',r=>{if(new URL(r.url()).origin!==new URL(local.url).origin)foreign.push('foreign');});
        const check=async()=>{
          assert(await page.getByText('Selected slicer: '+(adapter==='orca'?'OrcaSlicer':'PrusaSlicer'),{exact:true}).isVisible());
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
          assert.equal(await page.locator('input:checked').count(),0);stages++;
        };
        try {
          assert.equal((await page.goto(local.url)).status(),200);await check();
          await submit(page,'Allow local reading');await check();
          await page.locator('input[type=radio]').first().focus();await page.keyboard.press('Space');await submit(page,'Use this folder');await check();
          assert(await page.getByText('Choose one vendor bundle',{exact:true}).isVisible());
          const label=adapter==='orca'?'Chosen.json':'Chosen.ini';
          const choice=page.getByLabel(label,{exact:true});assert.notEqual(await choice.inputValue(),label);
          await choice.check();await submit(page,'Use this vendor bundle');await check();
          await page.locator('input[type=radio]').first().check();await submit(page,'Read printer presets');await check();
          await page.locator('input[type=checkbox]').first().check();await submit(page,'Review selected metadata');await check();
          const raw=await page.locator('pre').textContent(),digest=hash(raw);
          assert.equal(JSON.parse(raw)[0].adapter_id,adapter);assert(!raw.includes('Chosen'));assert(!raw.includes('private-account'));
          assert.equal(await page.locator('input[name=digest]').inputValue(),digest);
          await submit(page,'Approve local preview');await check();
          const end=await local.stop(true);stopped=true;
          assert.equal(end.Stage,'consumed');assert.equal(end.Digest,digest);assert.equal(end.Calls,adapter==='orca'?4:3);
          assert.deepEqual(errors,[]);assert.deepEqual(foreign,[]);
          results.push({engine,viewport,adapter,stages,status:'passed'});
        } finally {await page.close();if(!stopped)await local.stop();}
      }
    } finally {await browser.close();}
  }
  const bytes=fs.readFileSync('/fixtures/consent-http-fixture');
  fs.writeFileSync('/evidence/adapter-browser-results.json',JSON.stringify({scope:'three-engine actual HTTP synthetic adapter consent; no native UI, real profiles or remote transfer',fixture:{bytes:bytes.length,sha256:hash(bytes)},results},null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({passed:results.length,stages:results.reduce((n,r)=>n+r.stages,0)}));
})().catch(error=>{console.error(error);process.exitCode=1;});
