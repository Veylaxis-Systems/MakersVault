// Actual loopback HTTP/forms in three engines. Remote API/readers are explicit
// synthetic dependencies; separate gate_make_plate_transfer.py proves HTTPS wire.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {createHash} = require('node:crypto');
const {spawn} = require('node:child_process');
const {createRequire} = require('node:module');
const {chromium, firefox, webkit} = createRequire('/deps/package.json')('playwright-core');
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
async function bounded(promise, ms=5000) {
  let timer;
  try { return await Promise.race([promise, new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('fixture deadline')),ms);})]); }
  finally { clearTimeout(timer); }
}
async function fixture(adapter) {
  const child=spawn('/fixtures/consent-http-fixture',['--transfer-'+adapter+'-fixture'],{stdio:['pipe','pipe','pipe'],env:{}});
  let pending='',stderr='',waiter=null; const queue=[];
  const ended=new Promise((resolve,reject)=>{child.once('close',(code,signal)=>resolve({code,signal}));child.once('error',reject);});
  child.stdout.on('data',chunk=>{
    pending+=chunk.toString();if(pending.length>16384){child.kill('SIGKILL');return;}
    let index;
    while((index=pending.indexOf('\n'))>=0){
      const line=pending.slice(0,index);pending=pending.slice(index+1);
      try { const value=JSON.parse(line);if(waiter){const resolve=waiter;waiter=null;resolve(value);}else queue.push(value); }
      catch {child.kill('SIGKILL');}
    }
  });
  child.stderr.on('data',chunk=>{stderr+=chunk.toString().slice(0,4096-stderr.length);});child.stdin.on('error',()=>{});
  const next=()=>bounded(queue.length?Promise.resolve(queue.shift()):new Promise(resolve=>{waiter=resolve;}));
  try {
    const ready=await next();assert.equal(ready.Kind,'ready');
    assert.match(ready.URL,/^http:\/\/127\.0\.0\.1:\d+\/preset-preview\/[a-f0-9]{64}$/);
    return {url:ready.URL,async command(value){child.stdin.write(JSON.stringify(value)+'\n');const record=await next();assert.equal(record.Kind,'snapshot');return record;},async stop(){
      child.stdin.end('"stop"\n');
      try { assert.deepEqual(await bounded(ended),{code:0,signal:null}); }
      finally { if(child.exitCode===null&&child.signalCode===null){child.kill('SIGKILL');await ended;} }
      assert.equal((await next()).Kind,'closed');assert.equal(stderr,'');assert.equal(pending,'');assert.equal(queue.length,0);
      await assert.rejects(fetch(ready.URL,{signal:AbortSignal.timeout(1000)}));
    }};
  } catch(error){child.kill('SIGKILL');await ended;throw error;}
}
async function submit(page,name,status=200) {
  const [response]=await Promise.all([page.waitForNavigation({waitUntil:'load'}),page.getByRole('button',{name,exact:true}).click()]);
  assert.equal(response.status(),status);
}
(async()=>{
  const results=[];
  for(const [engine,launcher] of Object.entries({chromium,firefox,webkit})){
    const browser=await launcher.launch({headless:true});
    try {for(const viewport of [{width:1024,height:768},{width:390,height:844}]) for(const adapter of ['bambu','orca','prusa']) for(const scenario of ['send','revoked']){
      const local=await fixture(adapter),page=await browser.newPage({viewport});const foreign=[],errors=[];
      page.setDefaultTimeout(5000);page.on('pageerror',()=>errors.push('pageerror'));
      page.on('request',request=>{if(new URL(request.url()).origin!==new URL(local.url).origin)foreign.push('foreign');});
      let stages=0;
      const check=async()=>{assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.equal(await page.locator('input:checked').count(),0);stages++;};
      try {
        await page.goto(local.url);await check();
        let snapshot=await local.command('snapshot');assert.equal(snapshot.Claims,0);assert.equal(snapshot.Reads,0);
        await submit(page,'Connect to this vault');await check();assert(await page.getByText('1234-5678-9ABC',{exact:true}).isVisible());
        await submit(page,'Check vault approval');await check();assert(await page.getByRole('alert').isVisible());
        snapshot=await local.command('snapshot');assert.equal(snapshot.Reads,0);assert.equal(snapshot.Submits,0);
        await local.command('approve');await submit(page,'Check vault approval');await check();
        await submit(page,'Allow local reading');await check();
        await page.locator('input[type=radio]').first().check();await submit(page,'Use this folder');await check();
        if(adapter!=='bambu'){await page.locator('input[type=radio]').first().check();await submit(page,'Use this vendor bundle');await check();}
        await page.locator('input[type=radio]').first().check();await submit(page,'Read printer presets');await check();
        await page.locator('input[type=checkbox]').first().check();await submit(page,'Review selected metadata');await check();
        const raw=await page.locator('pre').textContent(),digest=hash(raw);
        assert.equal(await page.locator('input[name=digest]').inputValue(),digest);assert(!raw.includes('private-account'));
        snapshot=await local.command('snapshot');assert.equal(snapshot.Submits,0);
        if(scenario==='revoked')await local.command('revoke');
        await submit(page,'Send reviewed metadata',scenario==='send'?200:409);await check();
        snapshot=await local.command('snapshot');assert.equal(snapshot.Submits,1);
        if(scenario==='send'){
          assert.equal(snapshot.Stage,'submitted');assert.equal(snapshot.Digest,digest);
          assert(await page.getByRole('heading',{name:'Metadata sent for review'}).isVisible());
          assert.equal(await page.getByRole('button',{name:'Start over',exact:true}).count(),0);
        } else {
          assert.equal(snapshot.Stage,'failed');assert.equal(snapshot.Digest,'');
          assert(await page.getByRole('alert').filter({hasText:'Check your MakersVault tab'}).isVisible());
          assert(!(await page.content()).includes('PRIVATE_REMOTE_DIAGNOSTIC'));
        }
        assert.equal(await page.locator('pre').count(),0);assert.deepEqual(errors,[]);assert.deepEqual(foreign,[]);
        results.push({engine,viewport,adapter,scenario,stages,status:'passed'});
      } finally {await page.close();await local.stop();}
    }} finally {await browser.close();}
  }
  const bytes=fs.readFileSync('/fixtures/consent-http-fixture');
  fs.writeFileSync('/evidence/transfer-browser-results.json',JSON.stringify({scope:'actual HTTP synthetic transfer consent; no native UI, real profiles or real remote API',fixture:{bytes:bytes.length,sha256:hash(bytes)},results},null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({passed:results.length,stages:results.reduce((sum,r)=>sum+r.stages,0)}));
})().catch(error=>{console.error(error);process.exitCode=1;});
