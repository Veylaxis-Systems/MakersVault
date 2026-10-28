// Test-only React entry with explicit in-memory API responses. No OS protocol is
// launched and no live vault is used. API authorization has separate real checks.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createRequire}=require('node:module');
const {chromium,firefox,webkit}=createRequire('/deps/package.json')('playwright-core');
const ORIGIN='https://preset-fixture.example.test';
const requestID='12345678-1234-1234-1234-123456789abc',capability='a'.repeat(64),digest='b'.repeat(64);
const copy=value=>JSON.parse(JSON.stringify(value));
function saved(candidate){return {id:'fixture-preset',machine_id:'fixture-machine',label:'Saved layout',current_version:3,archived_at:null,machine_available:true,snapshot:{id:'fixture-snapshot',version:3,sha256:digest,content:{schema_version:1,imported:copy(candidate),overrides:{max_height_mm:180},effective:{...copy(candidate),max_height_mm:180},override_actor:'fixture-owner',captured_at:'2026-10-28'}}};}
async function prepare(browser,viewport,adapter){
  const context=await browser.newContext({viewport}),page=await context.newPage();page.setDefaultTimeout(7000);
  const candidate=JSON.parse(fs.readFileSync(`/goldens/preset-${adapter}-v1.json`,'utf8'));
  const state={candidate,presets:[saved(candidate)],request:null,commits:[],approvals:0,creates:0,reads:0,mutations:[],errors:[],unexpected:[],conflict:false};
  page.on('pageerror',()=>state.errors.push('pageerror'));
  await page.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==ORIGIN){state.unexpected.push('foreign');await route.abort();return;}
    const respond=(data,status=200)=>route.fulfill({status,contentType:'application/json',headers:{'Cache-Control':'no-store'},body:JSON.stringify(data)});
    if(url.pathname.startsWith('/api/')){
      if(req.method()!=='GET'){
        assert.equal(req.headers()['x-csrf-token'],'synthetic-browser-fixture-csrf');assert(!req.headers().authorization);
        state.mutations.push(url.pathname);
      }
      if(url.pathname==='/api/printer-presets'){
        assert.equal(url.searchParams.get('machine_id'),'fixture-machine');
        state.reads++;return respond({items:copy(state.presets.filter(p=>!p.archived_at||url.searchParams.get('include_archived')==='true')),has_more:false});
      }
      if(url.pathname==='/api/preset-imports'&&req.method()==='POST'){
        assert.equal(req.postDataJSON().adapter_id,adapter);state.creates++;
        state.request={id:requestID,state:'pending',adapter_id:adapter,origin:ORIGIN,expires_at:Math.floor(Date.now()/1000)+300,matching_code:null,preview:null,preview_digest:null,receipt:null};
        const launch='makersvault-open://import-presets?'+new URLSearchParams({v:'1',endpoint:ORIGIN+'/api/preset-imports/'+requestID,capability,adapter});
        return respond({...copy(state.request),launch_url:launch},201);
      }
      if(url.pathname===`/api/preset-imports/${requestID}`&&req.method()==='GET')return respond(copy(state.request));
      if(url.pathname===`/api/preset-imports/${requestID}/approve`){
        assert.equal(req.postDataJSON().matching_code,'1234-5678-9ABC');state.approvals++;state.request.state='approved';return respond(copy(state.request));
      }
      if(url.pathname===`/api/preset-imports/${requestID}/commit`){
        state.commits.push(req.postDataJSON());
        if(state.conflict){state.conflict=false;return respond({detail:'Preset changed; review the current version before refreshing'},409);}
        state.presets[0].current_version=4;state.presets[0].snapshot.version=4;
        state.presets[0].label=req.postDataJSON().selections[0].label;
        state.request.state='committed';return respond({id:requestID,presets:[{preset_id:'fixture-preset',snapshot_id:'new-snapshot',version:4}]});
      }
      if(url.pathname===`/api/preset-imports/${requestID}/cancel`){state.request.state='cancelled';return respond({id:requestID,state:'cancelled'});}
      if(url.pathname==='/api/printer-presets/fixture-preset/archive'){state.presets[0].archived_at='2026-10-28';return respond({ok:true});}
      if(url.pathname==='/api/printer-presets/fixture-preset/restore'){state.presets[0].archived_at=null;return respond({ok:true});}
      state.unexpected.push('unknown API');return respond({detail:'unknown synthetic fixture route'},404);
    }
    const relative=url.pathname==='/'?'index.html':url.pathname.slice(1);
    const target=path.resolve('/fixtures/site',relative);
    if(!target.startsWith('/fixtures/site/')||!fs.existsSync(target)){state.unexpected.push('unknown asset');await route.abort();return;}
    return route.fulfill({path:target,contentType:relative.endsWith('.js')?'text/javascript':relative.endsWith('.css')?'text/css':'text/html'});
  });
  return {page,state,close:()=>context.close()};
}
async function privacy(page,state){
  assert(!(await page.content()).includes(capability));
  assert(!(await page.evaluate(()=>JSON.stringify(localStorage)+JSON.stringify(sessionStorage)+location.href)).includes(capability));
  assert.equal(await page.locator('a[href^="makersvault-open:"]').count(),0);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(state.errors,[]);assert.deepEqual(state.unexpected,[]);
}
async function stage(page,state){
  state.request.state='staged';state.request.preview_digest=digest;
  state.request.preview={schema_version:1,presets:[copy(state.candidate),{...copy(state.candidate),source:{...state.candidate.source,name:'Unsupported tooling'},reasons:['unsupported_tool_count']}]};
  await page.getByRole('button',{name:'Refresh request status',exact:true}).click();
  await page.getByRole('button',{name:'Save selected presets to Fixture printer',exact:true}).waitFor();
}
(async()=>{
  const results=[];
  for(const [engine,launcher] of Object.entries({chromium,firefox,webkit})){
    const browser=await launcher.launch({headless:true});
    try {
      for(const viewport of [{width:1024,height:768},{width:390,height:844}]) for(const adapter of ['bambu','orca','prusa']){
        const {page,state,close}=await prepare(browser,viewport,adapter);
        try {
          await page.goto(ORIGIN);await page.getByRole('heading',{name:'Saved layout · v3'}).waitFor();
          await page.getByLabel('Slicer',{exact:true}).selectOption(adapter);
          await page.getByRole('button',{name:'Start preset import',exact:true}).click();
          await page.getByRole('button',{name:'Open bridge for this request',exact:true}).waitFor();
          assert.equal(state.creates,1);assert.equal(state.approvals,0);await privacy(page,state);
          state.request.state='claimed';state.request.matching_code='1234-5678-9ABC';
          await page.getByRole('button',{name:'Refresh request status',exact:true}).click();
          const approve=page.getByRole('button',{name:'Approve this workstation request',exact:true});await approve.waitFor();assert(await approve.isDisabled());
          await page.getByLabel('The code, vault address and slicer match the bridge page on my workstation.',{exact:true}).check();
          await approve.click();await page.getByText('Return to the bridge page, check approval, select your source and review the exact metadata before sending it here.',{exact:true}).waitFor();
          assert.equal(state.approvals,1);await stage(page,state);
          const save=page.getByRole('button',{name:'Save selected presets to Fixture printer',exact:true});assert(await save.isDisabled());
          const articles=page.locator('article'),review=articles.first();
          assert(await articles.nth(1).locator('input[type=checkbox]').first().isDisabled());
          await review.locator('input[type=checkbox]').first().check();
          await review.getByLabel('Save as',{exact:true}).selectOption('fixture-preset');
          await review.getByLabel('Preset label',{exact:true}).fill('Reviewed refreshed layout');
          await review.getByText('Separate layout overrides',{exact:true}).click();
          await review.locator('textarea').fill('{"max_height_mm":175}');
          await save.click();await page.getByRole('status').filter({hasText:'Confirm the separate layout overrides'}).waitFor();assert.equal(state.commits.length,0);
          await review.getByLabel('I reviewed these separate overrides against the newly imported geometry.',{exact:true}).check();
          state.conflict=true;await save.click();await page.getByRole('status').filter({hasText:'Preset changed'}).waitFor();
          assert.equal(state.commits.length,1);assert.equal(state.commits[0].selections[0].expected_version,3);
          assert.equal(await review.getByLabel('Preset label',{exact:true}).inputValue(),'Reviewed refreshed layout');
          await save.click();await page.getByRole('heading',{name:'Reviewed refreshed layout · v4',exact:true}).waitFor();
          assert.deepEqual(state.commits[1],{preview_digest:digest,selections:[{index:0,machine_id:'fixture-machine',label:'Reviewed refreshed layout',preset_id:'fixture-preset',expected_version:3,overrides:{max_height_mm:175}}]});
          await page.getByRole('button',{name:'Archive',exact:true}).click();await page.getByText('No saved presets in this view.',{exact:true}).waitFor();
          await page.getByLabel('Include archived',{exact:true}).check();await page.getByRole('button',{name:'Restore',exact:true}).click();
          await page.getByRole('button',{name:'Archive',exact:true}).waitFor();await privacy(page,state);
          results.push({engine,viewport,adapter,scenario:'review-refresh-conflict-archive',status:'passed'});
        } finally {await close();}
      }
      for(const scenario of ['viewer','archived','cancel','expired']){
        const viewport={width:390,height:844},{page,state,close}=await prepare(browser,viewport,'bambu');
        try {
          await page.goto(ORIGIN+(scenario==='viewer'?'/?role=viewer':scenario==='archived'?'/?archived=1':''));
          await page.getByRole('heading',{name:'Saved layout · v3'}).waitFor();
          if(scenario==='viewer'||scenario==='archived'){
            assert.equal(await page.getByRole('button',{name:'Start preset import',exact:true}).count(),0);assert.deepEqual(state.mutations,[]);
            if(scenario==='viewer')assert.equal(await page.getByRole('button',{name:'Archive',exact:true}).count(),0);
          } else {
            await page.getByRole('button',{name:'Start preset import',exact:true}).click();await page.getByRole('button',{name:'Open bridge for this request',exact:true}).waitFor();
            if(scenario==='cancel')await page.getByRole('button',{name:'Cancel import',exact:true}).click();
            else {state.request.expires_at=Math.floor(Date.now()/1000)-1;await page.getByRole('button',{name:'Refresh request status',exact:true}).click();}
            await page.getByRole('button',{name:'Start preset import',exact:true}).waitFor();
            assert.equal(await page.getByRole('button',{name:'Open bridge for this request',exact:true}).count(),0);assert.equal(state.commits.length,0);
          }
          await privacy(page,state);results.push({engine,viewport,adapter:'bambu',scenario,status:'passed'});
        } finally {await close();}
      }
    } finally {await browser.close();}
  }
  fs.writeFileSync('/evidence/settings-browser-results.json',JSON.stringify({scope:'isolated real React UI with synthetic API responses; no native launch or live vault',results},null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({passed:results.length}));
})().catch(error=>{console.error(error);process.exitCode=1;});
