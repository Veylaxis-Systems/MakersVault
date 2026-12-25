// Real dedicated workers, CSP and WebAssembly; public/synthetic models only.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const http=require('node:http');
const {spawn}=require('node:child_process');
const {createRequire}=require('node:module');
const {chromium,firefox,webkit}=createRequire('/deps/package.json')('playwright-core');
const {zipSync,strToU8}=createRequire('/web/package.json')('fflate');
const policy={version:1,active_jobs:1,queue_limit:8,automatic_max_bytes:16*1024**2,automatic_max_triangles:100000,
  automatic_3mf_expanded_bytes:64*1024**2,automatic_3mf_entries:256,automatic_memory_bytes:128*1024**2,automatic_timeout_seconds:10,
  detail_max_bytes:64*1024**2,detail_max_triangles:500000,detail_3mf_expanded_bytes:256*1024**2,detail_3mf_entries:1000,
  detail_memory_bytes:256*1024**2,detail_timeout_seconds:30,automatic_step_enabled:true};
const vertices=Array.from({length:60000},(_,i)=>`<vertex x="${i%3}" y="${i%2}" z="${i%5}"/>`).join('');
const triangles=Array.from({length:20000},(_,i)=>`<triangle v1="${i*3}" v2="${i*3+1}" v3="${i*3+2}"/>`).join('');
const large=Buffer.from(zipSync({'3D/3dmodel.model':strToU8(`<model><resources><object id="1"><mesh><vertices>${vertices}</vertices><triangles>${triangles}</triangles></mesh></object></resources><build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 10 20 30"/></build></model>`)}));
const csp="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'none'";

async function run(type,engine) {
  const browser=await type.launch({headless:engine!=='firefox',env:{...process.env,LIBGL_ALWAYS_SOFTWARE:'1'}});
  const context=await browser.newContext();
  const page=await context.newPage(), errors=[],unexpected=[];
  const diagnostics=[];
  page.on('console',message=>{if(message.type()==='error'||message.type()==='warning')diagnostics.push(message.text());});
  page.on('requestfailed',request=>diagnostics.push(`${request.url()}: ${request.failure()?.errorText}`));
  let timeout=30, held;
  page.on('pageerror',error=>errors.push(error.message));
  const server=http.createServer((request,response)=>{
    const url=new URL(request.url,'http://localhost');
    const headers={'Content-Security-Policy':csp,'X-Content-Type-Options':'nosniff'};
    const send=(type,body)=>{response.writeHead(200,{...headers,'Content-Type':type});response.end(body);};
    if(url.pathname==='/favicon.ico') {response.writeHead(204);return response.end();}
    if(url.pathname==='/api/settings/preview-policy') return send('application/json',JSON.stringify({...policy,detail_timeout_seconds:timeout}));
    if(url.pathname==='/model/large.3mf') return send('model/3mf',large);
    if(url.pathname==='/model/cube.step') return send('model/step',fs.readFileSync('/web/node_modules/occt-import-js/test/testfiles/simple-basic-cube/cube.stp'));
    if(url.pathname==='/model/assembly.step') return send('model/step',fs.readFileSync('/web/node_modules/occt-import-js/test/testfiles/cax-if/as1-oc-214.stp'));
    if(url.pathname==='/model/bad.step') return send('model/step','not a STEP file');
    if(url.pathname==='/model/slow.stl') {held=response;return;}
    const relative=url.pathname==='/'?'index.html':url.pathname.slice(1),target=path.resolve('/fixtures/site',relative);
    if(!target.startsWith('/fixtures/site/')||!fs.existsSync(target)){unexpected.push(url.pathname);response.writeHead(404);return response.end();}
    return send(relative.endsWith('.wasm')?'application/wasm':relative.endsWith('.js')?'text/javascript':relative.endsWith('.css')?'text/css':'text/html',fs.readFileSync(target));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const origin=`http://127.0.0.1:${server.address().port}`;
  await context.addInitScript(()=>{window.__MAKERSVAULT_CONFIG__={apiUrl:location.origin+'/api'};});
  context.on('request',request=>{if(new URL(request.url()).origin!==origin)unexpected.push(request.url());});
  const preview=(file,ext,detail=true)=>page.evaluate(async([file,ext,detail])=>window.previewFixture(file,ext,detail),[file,ext,detail]);
  try {
    await page.goto(origin);await page.waitForFunction(()=>typeof window.previewFixture==='function');
    assert(await page.evaluate(()=>window.fixtureEvalBlocked),'JS eval must remain blocked');
    const start=Date.now(), cube=await preview('/model/cube.step','step');
    assert.equal(cube.ok,true,JSON.stringify(cube));assert.equal(cube.triangles,12);assert(cube.finite);
    const assembly=await preview('/model/assembly.step','stp');assert.equal(assembly.ok,true,JSON.stringify(assembly));assert(assembly.triangles>12);
    const result=await preview('/model/large.3mf','3mf',false);assert.equal(result.ok,true,JSON.stringify(result));
    assert.equal(result.triangles,20000);assert.deepEqual(result.bounds,[10,20,30,12,21,34]);assert(result.finite);
    assert.equal((await preview('/model/cube.step','step',false)).triangles,12);
    const malformed=await preview('/model/bad.step','step');
    assert.equal(malformed.reason,'malformed_step',JSON.stringify(malformed));
    const cancelled=preview('/model/slow.stl','stl');
    for(let attempt=0;!held&&attempt<500;attempt++) await new Promise(resolve=>setTimeout(resolve,10));
    assert(held,'stalled request reached server');
    await page.evaluate(()=>window.cancelPreviewFixture());assert.equal((await cancelled).reason,'cancelled');
    held.destroy();held=null;
    // Queue is released after cancellation, including a stalled download.
    assert.equal((await preview('/model/cube.step','step')).ok,true);
    await page.goto(origin+'/?viewer');
    await page.locator('[data-detail-preview-state="ready"]').waitFor({timeout:30000});
    assert.equal(await page.locator('canvas').count(),1);
    timeout=0.05;
    await page.goto(origin);await page.waitForFunction(()=>typeof window.previewFixture==='function');
    const deadlineStart=Date.now();
    assert.equal((await preview('/model/slow.stl','stl')).reason,'timeout');
    assert(Date.now()-deadlineStart<5000,'deadline includes stalled downloads');
    held?.destroy();held=null;
    assert.deepEqual(unexpected,[]);assert.deepEqual(errors,[]);
    console.log(JSON.stringify({engine,passed:true,cubeTriangles:cube.triangles,assemblyTriangles:assembly.triangles,large3mfTriangles:result.triangles,elapsedMs:Date.now()-start,cspUnchanged:true}));
  } catch(error) {console.error(JSON.stringify({engine,errors,unexpected,diagnostics}));throw error;}
  finally {await context.close();await browser.close();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
}
(async()=>{
  const display=spawn('Xvfb',[':99','-screen','0','1360x900x24','-ac'],{stdio:'ignore'});
  const deadline=setTimeout(()=>{console.error('Preview browser test exceeded 180 seconds');display.kill();process.exit(1);},180000);
  process.env.DISPLAY=':99';
  try {
    for(let attempt=0;!fs.existsSync('/tmp/.X11-unix/X99')&&attempt<100;attempt++)await new Promise(resolve=>setTimeout(resolve,50));
    assert(fs.existsSync('/tmp/.X11-unix/X99'),'virtual display started');
    for(const [engine,type] of Object.entries({chromium,firefox,webkit}))await run(type,engine);
  } finally {clearTimeout(deadline);display.kill();}
})().catch(error=>{console.error(error);process.exitCode=1;});
