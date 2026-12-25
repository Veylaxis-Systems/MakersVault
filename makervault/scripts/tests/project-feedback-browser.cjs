// Synthetic, network-isolated UI checks using real picker, grid and API clients.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium, firefox, webkit} = createRequire('/deps/package.json')('playwright-core');
const ORIGIN = 'https://project-fixture.example.test';
const folders = [
  {id:'drone',name:'Drone',parent_id:null,tags:[]},
  {id:'fuselage',name:'Fuselage',parent_id:'drone',tags:[]},
  {id:'unrelated',name:'Other prints',parent_id:null,tags:[]},
];
const asset = (id,folder_id,name=id) => ({id,name,filename:`${id}.scad`,folder_id,tags:[],size:8,mime:'text/plain',url:`/files/${id}.scad`,
  supporting_file_count:0,preview_status:'skipped_policy',preview_reason:'unsupported_type',preview_attempts:0,preview_policy_version:1});

async function run(browser, engine, viewport) {
  const context = await browser.newContext({viewport});
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const original = asset('member','drone','Shared drone part');
  const models = [original,...Array.from({length:43},(_,i)=>asset(`part-${String(i).padStart(2,'0')}`,'fuselage')),asset('loose',null),asset('other','unrelated')];
  const members = new Set(['member']), otherProject = new Set(['member']);
  const calls=[], errors=[], unexpected=[], answered=[];
  const waitForAnswers = async count => {
    const deadline=Date.now()+10000;
    while(answered.length<count && Date.now()<deadline) await new Promise(resolve=>setTimeout(resolve,10));
    assert.equal(answered.length,count,'expected confirmation dialogs answered');
  };
  let cleanup = false, confirmCleanup = true, cancelRemoval = false;
  page.on('pageerror', error => errors.push(error.message));
  page.on('dialog', dialog => {
    if (dialog.type() !== 'confirm') errors.push(`Unexpected ${dialog.type()}: ${dialog.message()}`);
    const answer = cancelRemoval || (dialog.message().includes('relationship(s)') && !confirmCleanup) ? dialog.dismiss() : dialog.accept();
    answer.then(()=>answered.push(dialog.message())).catch(error => errors.push(error.message));
  });
  await page.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    const reply = (body,status=200,headers={}) => route.fulfill({status,contentType:'application/json',body:JSON.stringify(body),headers});
    if (url.origin!==ORIGIN) {unexpected.push(url.origin);return route.abort();}
    if (url.pathname.startsWith('/api/')) {
      calls.push({path:url.pathname,method:request.method(),query:Object.fromEntries(url.searchParams)});
      if (url.pathname==='/api/folders') return reply(folders);
      if (url.pathname==='/api/machines' || url.pathname==='/api/tags') return reply([]);
      if (url.pathname==='/api/assets') return reply(url.searchParams.has('project_id')?models.filter(a=>members.has(a.id)):models);
      if (url.pathname==='/api/project/project-a/candidates') {
        const p=url.searchParams, start=Number(p.get('offset')||0), limit=Number(p.get('limit'));
        assert.equal(limit,40);
        const found=models.filter(a=>!members.has(a.id) && (!p.has('folder_id') || a.folder_id===p.get('folder_id')) &&
          (!p.has('unfiled') || a.folder_id===null) && (!p.has('q') || a.name.includes(p.get('q'))));
        return reply(found.slice(start,start+limit),200,{'X-Has-More':String(found.length>start+limit),'X-Next-Offset':String(start+Math.min(limit,found.length-start))});
      }
      const match=/^\/api\/project\/project-a\/items\/([^/]+)$/.exec(url.pathname);
      if (match) {
        assert(request.headers()['x-csrf-token']);
        if (request.method()==='POST') {members.add(match[1]);return reply({project_id:'project-a',asset_id:match[1]},201);}
        assert.equal(request.method(),'DELETE');
        if (cleanup && !url.searchParams.has('confirm_relationship_cleanup')) return reply({detail:{code:'relationship_cleanup_confirmation_required',relationship_count:2}},409);
        members.delete(match[1]);return reply({ok:true});
      }
      unexpected.push(`${request.method()} ${url.pathname}`); return reply({detail:'Unexpected route'},500);
    }
    const relative=url.pathname==='/'?'index.html':url.pathname.slice(1), target=path.resolve('/fixtures/site',relative);
    if (!target.startsWith('/fixtures/site/') || !fs.existsSync(target)) {unexpected.push(url.pathname);return route.abort();}
    return route.fulfill({path:target,contentType:relative.endsWith('.js')?'text/javascript':relative.endsWith('.css')?'text/css':'text/html'});
  });
  try {
    await page.goto(ORIGIN);
    const cardRemove=page.getByRole('button',{name:'Remove from Project',exact:true});
    await cardRemove.waitFor();
    assert.equal(await page.getByRole('button',{name:/Move to library Trash|^Delete/}).count(),0);
    cancelRemoval=true;await cardRemove.click();await waitForAnswers(1);assert(members.has('member'));
    cancelRemoval=false;cleanup=true;confirmCleanup=false;
    await cardRemove.click();await waitForAnswers(3);await cardRemove.waitFor();
    assert(members.has('member'));
    confirmCleanup=true;
    const removed=page.waitForResponse(response=>response.request().method()==='DELETE' && response.url().includes('confirm_relationship_cleanup=true'));
    await cardRemove.click();await waitForAnswers(5);await removed;
    assert(!members.has('member'));assert(otherProject.has('member'));assert.deepEqual(models[0],original);
    await page.getByRole('button',{name:'Add existing items',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Add existing Project items'});
    await dialog.getByRole('button',{name:'Drone',exact:true}).waitFor();
    assert.equal(calls.filter(c=>c.path.endsWith('/candidates')).length,0,'no asset fetch until folder expansion/search');
    await dialog.getByRole('button',{name:'Drone',exact:true}).click();
    await dialog.getByRole('button',{name:'Fuselage',exact:true}).click();
    await dialog.getByText('part-39',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('part-40',{exact:true}).count(),0);
    assert(calls.filter(c=>c.path.endsWith('/candidates')).every(c=>['drone','fuselage'].includes(c.query.folder_id)));
    await dialog.locator('div.rounded-lg').filter({has:page.getByText('part-00',{exact:true})}).getByRole('button',{name:'Add',exact:true}).click();
    await dialog.getByText('part-00',{exact:true}).waitFor({state:'detached'});
    await dialog.getByRole('button',{name:'Load more models'}).click();
    await dialog.getByText('part-42',{exact:true}).waitFor();
    await dialog.getByText('part-40',{exact:true}).waitFor();
    assert.equal(calls.filter(c=>c.path.endsWith('/candidates')&&c.query.folder_id==='fuselage').at(-1).query.offset,'39');
    await dialog.getByLabel('Search available models').fill('other');
    await dialog.getByRole('button',{name:'Search',exact:true}).click();
    await dialog.getByText('other',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('part-42',{exact:true}).count(),0);
    await dialog.getByRole('button',{name:'Browse folders'}).click();
    await dialog.getByRole('button',{name:'Unfiled models',exact:true}).click();
    await dialog.getByText('loose',{exact:true}).waitFor();
    await page.keyboard.press('Escape');await dialog.waitFor({state:'detached'});
    // Bulk Project view must expose membership removal, never library-wide Trash.
    await page.getByLabel('Select part-00',{exact:true}).check();
    assert.equal(await page.getByRole('button',{name:'Move to library Trash…',exact:true}).count(),0);
    assert.equal(await page.getByRole('button',{name:'Remove from Project',exact:true}).count(),2);
    assert(!calls.some(c=>c.method==='DELETE' && c.path.startsWith('/api/asset/')));
    assert.deepEqual(unexpected,[]);assert.deepEqual(errors,[]);
    console.log(JSON.stringify({engine,width:viewport.width,passed:true,candidateRequests:calls.filter(c=>c.path.endsWith('/candidates')).length}));
  } catch (error) {
    console.error({engine,width:viewport.width,errors,unexpected,calls:calls.slice(-6)});
    throw error;
  } finally {await context.close();}
}
(async()=>{
  for (const [engine,type] of Object.entries({chromium,firefox,webkit})) {
    const browser=await type.launch({headless:true});
    try {for(const viewport of [{width:1360,height:1000},{width:390,height:844}]) await run(browser,engine,viewport);}
    finally {await browser.close();}
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
