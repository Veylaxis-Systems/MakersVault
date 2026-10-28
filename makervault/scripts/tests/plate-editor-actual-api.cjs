// Actual React -> same-origin proxy -> complete main ASGI app -> child geometry
// workers -> SQLite. Test-only HTTP inside an isolated Docker network, not TLS or
// physical workstation qualification. Never starts a slicer.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),crypto=require('node:crypto');
const {createRequire}=require('node:module');
const {chromium,firefox,webkit}=createRequire('/deps/package.json')('playwright-core');
const origin='http://127.0.0.1:8080',backend='http://plate-api:8000';
const server=http.createServer((req,res)=>{
  if(req.url.startsWith('/api/')){
    const upstream=http.request(backend+req.url.slice(4),{method:req.method,headers:{...req.headers,host:'plate-api:8000'}},response=>{res.writeHead(response.statusCode,response.headers);response.pipe(res);});
    upstream.on('error',()=>{if(!res.headersSent)res.writeHead(502);res.end();});
    req.on('aborted',()=>upstream.destroy());res.on('close',()=>{if(!res.writableEnded)upstream.destroy();});
    req.pipe(upstream);return;
  }
  const relative=new URL(req.url,origin).pathname,target=path.resolve('/fixtures/site',relative==='/'?'index.html':relative.slice(1));
  if(!target.startsWith('/fixtures/site/')||!fs.existsSync(target)){res.writeHead(404).end();return;}
  res.writeHead(200,{'Content-Type':target.endsWith('.js')?'text/javascript':target.endsWith('.css')?'text/css':'text/html','Cache-Control':'no-store'});fs.createReadStream(target).pipe(res);
});
(async()=>{
  const deadline=Date.now()+30000;
  while(true){try{if((await fetch(backend+'/health')).ok)break;}catch{}if(Date.now()>deadline)throw Error('Isolated main API did not start');await new Promise(r=>setTimeout(r,100));}
  await new Promise(resolve=>server.listen(8080,'127.0.0.1',resolve));
  const results=[];
  try{
    for(const [engine,launcher] of Object.entries({chromium,firefox,webkit})){
      const browser=await launcher.launch({headless:true});
      try{
        for(const viewport of [{width:1024,height:768},{width:390,height:844}]){
          const context=await browser.newContext({viewport}),page=await context.newPage();page.setDefaultTimeout(12000);
          const errors=[];page.on('pageerror',error=>errors.push(error.message));
          try{
            const login=await context.request.post(origin+'/api/login',{data:{username:'preset-owner',password:'test-preset-password'},headers:{Origin:origin}});
            assert.equal(login.status(),200);const loginData=await login.json();assert(!loginData.password_change_required);
            const headers={'Origin':origin,'X-CSRF-Token':loginData.csrf_token};
            await page.goto(origin+'/?real=1');
            await page.getByRole('button',{name:'Fixture plate v1',exact:true}).waitFor();
            await page.getByRole('button',{name:'Make Plate',exact:true}).click();
            await page.getByLabel('Printer preset',{exact:true}).selectOption('fixture-preset');
            await page.getByRole('button',{name:'Add STL from Project',exact:true}).click();
            await page.getByRole('button',{name:'Fixture · fixture.stl',exact:true}).click();
            await page.getByRole('button',{name:/^v1 · fixture.stl/}).click();
            await page.getByRole('heading',{name:'Review dimensions: fixture.stl',exact:true}).waitFor();
            assert(await page.getByRole('button',{name:'Add confirmed instances',exact:true}).isDisabled());
            await page.getByLabel('Quantity',{exact:true}).fill('2');await page.getByLabel('Quantity',{exact:true}).press('Tab');
            await page.getByLabel('I confirm these interpreted dimensions.',{exact:true}).check();
            await page.getByRole('button',{name:'Add confirmed instances',exact:true}).click();
            await page.getByRole('button',{name:'Arrange',exact:true}).click();
            await page.getByText('Current geometry check: layout valid.',{exact:false}).waitFor();
            const recipeName=`Actual ${engine} ${viewport.width}`;
            await page.getByLabel('Plate name',{exact:true}).fill(recipeName);
            await page.getByRole('button',{name:'Save recipe version',exact:true}).click();
            await page.getByText('Saved version 1. Source files are unchanged.',{exact:true}).waitFor();
            const list=await context.request.get(origin+'/api/project/fixture-project/plates');assert.equal(list.status(),200);
            const recipe=(await list.json()).items.find(row=>row.name===recipeName);assert(recipe);
            const firstResponse=await context.request.get(origin+'/api/plate-recipes/'+recipe.id);assert.equal(firstResponse.status(),200);
            const first=await firstResponse.json();assert(first.version.content.validation.valid);assert.equal(first.version.content.instances.length,2);
            assert(first.version.content.instances.every(i=>i.unit_scale===1&&i.units_confirmed&&i.source.sha256===first.version.content.instances[0].source.sha256));
            const exportURL=origin+'/api/plate-recipes/'+recipe.id+'/export';
            const downloadEvent=page.waitForEvent('download');
            const exportResponse=page.waitForResponse(response=>response.url()===exportURL);
            await page.getByRole('button',{name:'Download unsliced 3MF',exact:true}).click();
            const download=await downloadEvent, generated=await exportResponse;
            assert.equal(generated.status(),200);assert.equal(generated.headers()['cache-control'],'private, no-store');
            assert(generated.headers()['access-control-expose-headers'].includes('X-MakersVault-Plate-Identity'));
            const outputPath=`/evidence/actual-${engine}-${viewport.width}.3mf`;
            await download.saveAs(outputPath);assert.equal(await download.failure(),null);
            const exportBytes=fs.readFileSync(outputPath),exportSHA=crypto.createHash('sha256').update(exportBytes).digest('hex');
            assert.equal(exportSHA,generated.headers()['x-makersvault-content-sha256']);
            assert.equal(exportBytes.length,Number(generated.headers()['content-length']));
            assert.equal(download.suggestedFilename(),`plate-${generated.headers()['x-makersvault-plate-identity']}.3mf`);
            await page.getByText(/^Downloaded unsliced version 1\./).waitFor();
            assert(await page.getByRole('button',{name:'Prepare slicer link',exact:true}).isDisabled());
            const handoffAdapters=[];
            for(const [adapter,label] of Object.entries({bambu:'Bambu Studio',orca:'OrcaSlicer',prusa:'PrusaSlicer'})){
              await page.getByLabel('Open plate with',{exact:true}).selectOption(adapter);
              await page.getByRole('button',{name:'Prepare slicer link',exact:true}).click();
              const link=page.getByRole('link',{name:'Open in '+label,exact:true});await link.waitFor();
              const protocol=new URL(await link.getAttribute('href'));
              assert.equal(protocol.protocol,'makersvault-open:');
              assert.equal(protocol.searchParams.get('role'),'generated_plate');assert.equal(protocol.searchParams.get('adapter'),adapter);
              assert.equal(protocol.searchParams.get('sha256'),exportSHA);assert.equal(Number(protocol.searchParams.get('size')),exportBytes.length);
              assert.equal(protocol.searchParams.get('redeem'),origin+'/api/plates/handoff/redeem');
              // Deliberately do not click/launch native UI. Redeem the scoped grant
              // without cookies and compare exact bytes from the real worker.
              const response=await fetch(protocol.searchParams.get('redeem'),{headers:{Authorization:'MakerVault-Handoff '+protocol.searchParams.get('grant'),
                'X-MakerVault-Handoff-Tool':'open','X-MakerVault-Handoff-Role':'generated_plate','X-MakerVault-Handoff-Adapter':adapter}});
              assert.equal(response.status,200);assert.equal(crypto.createHash('sha256').update(Buffer.from(await response.arrayBuffer())).digest('hex'),exportSHA);
              handoffAdapters.push(adapter);
            }
            // Persist a truthful invalid draft: both copies deliberately overlap.
            // Packing order is stable instance identity, not the list's index.
            const anchor=first.version.content.instances[0],angle=anchor.transform.rotation_z_degrees*Math.PI/180;
            const corners=[anchor.source.bounds.min[0],anchor.source.bounds.max[0]].flatMap(x=>[anchor.source.bounds.min[1],anchor.source.bounds.max[1]].map(y=>[x*Math.cos(angle)-y*Math.sin(angle),x*Math.sin(angle)+y*Math.cos(angle)]));
            const left=Math.min(...corners.map(p=>p[0]))*anchor.unit_scale+anchor.transform.translation_mm[0];
            const front=Math.min(...corners.map(p=>p[1]))*anchor.unit_scale+anchor.transform.translation_mm[1];
            await page.getByRole('button',{name:/^2\. fixture.stl/}).click();
            await page.getByLabel('Left X (mm)',{exact:true}).fill(String(left));await page.getByLabel('Left X (mm)',{exact:true}).press('Tab');
            assert(await page.getByRole('button',{name:'Download unsliced 3MF',exact:true}).isDisabled());
            assert(await page.getByRole('button',{name:'Prepare slicer link',exact:true}).isDisabled());
            assert.equal(await page.getByRole('link',{name:/^Open in /}).count(),0);
            await page.getByLabel('Front Y (mm)',{exact:true}).fill(String(front));await page.getByLabel('Front Y (mm)',{exact:true}).press('Tab');
            await page.getByRole('button',{name:'Validate layout',exact:true}).click();
            await page.getByText('Insufficient object spacing',{exact:true}).first().waitFor();
            await page.getByRole('button',{name:'Save recipe version',exact:true}).click();await page.getByText('Saved version 2. Source files are unchanged.',{exact:true}).waitFor();
            const current=await (await context.request.get(origin+'/api/plate-recipes/'+recipe.id)).json();assert(!current.version.content.validation.valid);assert.equal(current.current_version,2);
            assert(await page.getByRole('button',{name:'Download unsliced 3MF',exact:true}).isDisabled());
            const invalidExport=await context.request.post(exportURL,{data:{version_id:current.version.id,sha256:current.version.sha256},headers});assert.equal(invalidExport.status(),422);
            const historical=await (await context.request.get(origin+'/api/plate-recipes/'+recipe.id+'/versions/1')).json();assert.deepEqual(historical.version,first.version);
            await page.getByLabel('Recipe version',{exact:true}).selectOption('1');await page.getByRole('heading',{name:recipeName+' · version 1',exact:true}).waitFor();
            // Check original source identity and the actual session/CSRF policy.
            const sourceID=first.version.content.instances[0].source.asset_id;
            assert.equal(sourceID,'fixture-asset');
            const denied=await context.request.post(origin+'/api/plate-recipes/'+recipe.id+'/versions',{data:{},headers:{Origin:origin}});
            assert.equal(denied.status(),403);
            const deniedExport=await context.request.post(exportURL,{data:{version_id:first.version.id,sha256:first.version.sha256},headers:{Origin:origin}});assert.equal(deniedExport.status(),403);
            const historicalExport=await context.request.post(exportURL,{data:{version_id:first.version.id,sha256:first.version.sha256},headers});assert.equal(historicalExport.status(),200);
            assert.equal(crypto.createHash('sha256').update(await historicalExport.body()).digest('hex'),exportSHA);
            const archived=await context.request.post(origin+'/api/plate-recipes/'+recipe.id+'/archive',{data:{},headers});assert.equal(archived.status(),200);
            const archivedExport=await context.request.post(exportURL,{data:{version_id:first.version.id,sha256:first.version.sha256},headers});assert.equal(archivedExport.status(),404);
            const restored=await context.request.post(origin+'/api/plate-recipes/'+recipe.id+'/restore',{data:{},headers});assert.equal(restored.status(),200);
            assert.deepEqual(errors,[]);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
            await page.screenshot({path:`/evidence/actual-${engine}-${viewport.width}.png`,fullPage:true});
            results.push({engine,viewport,recipe_id:recipe.id,versions:2,source_sha256:first.version.content.instances[0].source.sha256,first_recipe_sha256:first.version.sha256,invalid_second_version:true,original_version_equal:true,export_sha256:exportSHA,export_bytes:exportBytes.length,export_history_equal:true,invalid_dirty_archived_export_refused:true,exact_handoff_adapters:handoffAdapters,native_launch:false,status:'passed'});
          }catch(error){await page.screenshot({path:`/evidence/actual-failed-${engine}-${viewport.width}.png`,fullPage:true});fs.writeFileSync(`/evidence/actual-failed-${engine}-${viewport.width}.html`,await page.content());throw error;}
          finally{await context.close();}
        }
      }finally{await browser.close();}
    }
    fs.writeFileSync('/evidence/actual-browser-results.json',JSON.stringify({scope:'actual full main API and browser editor, real session/CSRF, worker geometry, SQLite persistence; disposable test-mode HTTP network, not production TLS/native import/slicer qualification',results},null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify({passed:results.length}));
  }finally{await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);process.exitCode=1;server.close();});
