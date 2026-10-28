// Real React/browser interactions with explicitly synthetic API responses.
// Geometry, authorization and persistence have separate real API tests.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {createRequire}=require('node:module');
const {chromium,firefox,webkit}=createRequire('/deps/package.json')('playwright-core');
const ORIGIN='https://plate-fixture.example.test',copy=v=>JSON.parse(JSON.stringify(v));
const source={asset_id:'fixture-asset',revision_id:'fixture-revision',sha256:'a'.repeat(64),bytes:184,filename:'fixture.stl',format:'binary',triangles:2,bounds:{min:[0,0,0],max:[10,20,5]}};
const geometry={bed_polygon_mm:[{x:0,y:0},{x:200,y:0},{x:200,y:200},{x:0,y:200}],exclusion_polygons_mm:[],max_height_mm:200,nozzle_diameter_mm:.4,source_origin_mm:{x:0,y:0}};
const snapshot={schema_version:1,imported:{...geometry,schema_version:1,adapter_id:'bambu',parser_version:'fixture',source:{name:'Fixture printer',model:'Fixture',variant:'0.4',kind:'system',application_version:'fixture',bundle_version:'fixture'},technology:'fdm',provenance:{},reasons:[]},overrides:{},effective:geometry,override_actor:null,captured_at:'2026-10-28T19:00:00Z'};
const preset={id:'fixture-preset',machine_id:'fixture-machine',label:'Fixture printer',current_version:1,archived_at:null,machine_available:true,snapshot:{id:'fixture-snapshot',version:1,sha256:'b'.repeat(64),content:snapshot}};
const presetReference={id:preset.id,snapshot_id:preset.snapshot.id,version:1,sha256:preset.snapshot.sha256,content:snapshot,machine:{id:'fixture-machine',name:'Fixture printer',category:'fdm_printer',manufacturer:null,model:null}};
const verdict=instances=>({algorithm:'conservative-bbox-v1',tolerance_mm:.000001,valid:instances.every(i=>i.transform),instances:instances.map(i=>({id:i.id,reasons:i.transform?[]:['not_placed']}))});
function content(body,arrange=false){
  const instances=body.instances.map((i,n)=>({id:i.id,source:copy(source),units:i.units,unit_scale:i.units==='inch'?25.4:1,units_confirmed:true,transform:arrange?{rotation_z_degrees:0,translation_mm:[1+n*12,1,0]}:copy(i.transform)}));
  return {schema_version:1,project_id:'fixture-project',preset:copy(presetReference),algorithm:'conservative-bbox-v1',spacing_mm:body.spacing_mm,clearance_mm:body.clearance_mm,tolerance_mm:.000001,instances,validation:verdict(instances),captured_at:'2026-10-28T19:00:00Z'};
}
function stored(id,name,body){return {id,project_id:'fixture-project',name,current_version:1,created_at:'2026-10-28T19:00:00Z',updated_at:'2026-10-28T19:00:00Z',archived_at:null,history:[{id:id+'-v1',version:1,sha256:'c'.repeat(64),created_at:'2026-10-28T19:00:00Z',content:content(body,true)}]};}
async function prepare(browser,viewport){
  const context=await browser.newContext({viewport}),page=await context.newPage();page.setDefaultTimeout(8000);
  const seed={instances:[{id:'seed-instance',units:'mm',transform:null}],spacing_mm:2,clearance_mm:1};
  const state={recipes:[stored('seed','Saved fixture',seed)],bodies:[],writes:[],errors:[],unexpected:[],conflict:false,hold:false,held:[],sourceState:'requires_byte_check'};
  page.on('pageerror',error=>state.errors.push(error.message));page.on('dialog',dialog=>dialog.accept());
  await page.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    const reply=(value,status=200)=>route.fulfill({status,contentType:'application/json',headers:{'Cache-Control':'no-store'},body:JSON.stringify(value)});
    if(url.origin!==ORIGIN){state.unexpected.push('foreign');return route.abort();}
    if(url.pathname.startsWith('/api/')){
      const p=url.pathname.slice(4),body=req.method()==='POST'?req.postDataJSON():null;
      if(body){state.writes.push(p);assert.equal(req.headers()['x-csrf-token'],'synthetic-browser-fixture-csrf');assert(!req.headers().authorization);}
      if(p==='/printer-presets')return reply({items:[copy(preset)],has_more:false});
      if(p==='/assets'){assert.equal(url.searchParams.get('project_id'),'fixture-project');return reply([{id:'fixture-asset',name:'Fixture artifact',filename:'fixture.stl',current_revision_id:'fixture-revision',size:184}]);}
      if(p==='/asset/fixture-asset/revisions')return reply([{id:'fixture-revision',revision_number:1,filename:'fixture.stl',content_state:'ready',sha256:source.sha256,size:184,is_current:true}]);
      if(p==='/project/fixture-project/plate-analysis'){
        assert.deepEqual(body,{revision_ids:['fixture-revision']});
        if(state.hold)return new Promise(resolve=>state.held.push(async()=>{try{await route.abort();}catch{}resolve();}));
        return reply({sources:[copy(source)],units:'undeclared',requires_dimension_confirmation:true});
      }
      if(p==='/project/fixture-project/plate-layout'){
        assert(!JSON.stringify(body).includes('bounds'));state.bodies.push(copy(body));
        const value=content(body,body.operation==='arrange');
        return reply({content:value,source_status:[{revision_id:source.revision_id,state:'verified',detached:false}],target_warnings:[],can_generate:value.validation.valid});
      }
      if(p==='/project/fixture-project/plates'){
        if(req.method()==='GET')return reply({items:state.recipes.filter(r=>url.searchParams.get('include_archived')==='true'||!r.archived_at).map(({history,...r})=>r)});
        assert.equal(body.expected_version,null);assert.equal(body.base_version_id,null);assert.deepEqual(body.preset,{id:'fixture-preset',version:1});
        assert(body.instances.every(i=>i.units_confirmed===true&&!i.source&&!i.bounds));state.bodies.push(copy(body));
        const row=stored('new-plate',body.name,body);row.history[0].content=content(body);state.recipes.push(row);
        return reply({id:row.id,version_id:row.history[0].id,version:1,sha256:'c'.repeat(64),validation:row.history[0].content.validation,source_status:[],target_warnings:[]},201);
      }
      const match=p.match(/^\/plate-recipes\/([^/]+)(.*)$/);
      if(match){
        const row=state.recipes.find(r=>r.id===match[1]),suffix=match[2];
        if(!row)return reply({detail:'not found'},404);
        if(suffix==='/archive'||suffix==='/restore'){row.archived_at=suffix==='/archive'?'2026-10-28T19:00:00Z':null;return reply(copy(row));}
        if(suffix==='/versions'){
          if(req.method()==='GET')return reply({items:[...row.history].reverse().map(({content,...v})=>v)});
          state.bodies.push(copy(body));
          if(state.conflict){state.conflict=false;return reply({detail:'Plate changed; reload and review before saving'},409);}
          assert.equal(body.expected_version,row.current_version);assert(row.history.some(v=>v.id===body.base_version_id));
          row.current_version++;row.name=body.name;
          const version={id:row.id+'-v'+row.current_version,version:row.current_version,sha256:'d'.repeat(64),created_at:'2026-10-28T19:01:00Z',content:content(body)};row.history.push(version);
          return reply({id:row.id,version_id:version.id,version:version.version,sha256:version.sha256,validation:version.content.validation,source_status:[],target_warnings:[]},201);
        }
        if(!suffix||/^\/versions\/\d+$/.test(suffix)){
          const version=suffix?row.history.find(v=>v.version===Number(suffix.split('/').at(-1))):row.history.at(-1);
          const {history,...recipe}=row;
          return reply({...recipe,version:copy(version),source_status:version.content.instances.map(i=>({instance_id:i.id,state:state.sourceState,detached:false})),target_warnings:[],requires_regeneration_check:true});
        }
      }
      state.unexpected.push(p);return reply({detail:'unknown fixture route'},404);
    }
    const relative=url.pathname==='/'?'index.html':url.pathname.slice(1),target=path.resolve('/fixtures/site',relative);
    if(!target.startsWith('/fixtures/site/')||!fs.existsSync(target)){state.unexpected.push('asset');return route.abort();}
    return route.fulfill({path:target,contentType:relative.endsWith('.js')?'text/javascript':relative.endsWith('.css')?'text/css':'text/html'});
  });
  return {page,state,close:async()=>{for(const finish of state.held)await finish();await context.close();}};
}
async function clean(page,state){assert.deepEqual(state.errors,[]);assert.deepEqual(state.unexpected,[]);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'horizontal overflow');assert.equal(await page.locator('a[href^="makersvault-"]').count(),0);}
async function ready(page){await page.getByRole('button',{name:'Saved fixture v1',exact:true}).waitFor();}
async function selectSource(page){
  await page.getByRole('button',{name:'Add STL from Project',exact:true}).click();
  await page.getByRole('button',{name:'Fixture artifact · fixture.stl',exact:true}).click();
  await page.getByRole('button',{name:/^v1 · fixture.stl/}).click();
}
(async()=>{
  const results=[];
  for(const [engine,launcher] of Object.entries({chromium,firefox,webkit})){
    const browser=await launcher.launch({headless:true});
    try{
      for(const viewport of [{width:1024,height:768},{width:390,height:844}]){
        const {page,state,close}=await prepare(browser,viewport);
        try{
          await page.goto(ORIGIN);await ready(page);
          await page.getByRole('button',{name:'Make Plate',exact:true}).click();
          await page.getByLabel('Printer preset',{exact:true}).selectOption('fixture-preset');
          await selectSource(page);
          const add=page.getByRole('button',{name:'Add confirmed instances',exact:true});await add.waitFor();assert(await add.isDisabled());
          await page.getByLabel('Source units',{exact:true}).selectOption('inch');await page.getByText('Interpreted size: 254 × 508 × 127 mm',{exact:true}).waitFor();
          await page.getByLabel('I confirm these interpreted dimensions.',{exact:true}).check();
          await page.getByLabel('Source units',{exact:true}).selectOption('mm');assert(await add.isDisabled());
          await page.getByLabel('Quantity',{exact:true}).fill('2');await page.getByLabel('Quantity',{exact:true}).press('Tab');
          await page.getByLabel('I confirm these interpreted dimensions.',{exact:true}).check();await add.click();
          await page.getByRole('heading',{name:'Instances (2/100)',exact:true}).waitFor();
          await page.getByRole('button',{name:'Arrange',exact:true}).click();
          const first=page.getByRole('button',{name:'Instance 1: fixture.stl',exact:true});await first.waitFor();
          // Hover performs the engine's visibility/stability/hit-target checks.
          // A raw SVG-group scroll/bounding-box read can race Firefox scrolling.
          await first.hover();const box=await first.locator('rect').boundingBox();assert(box);
          await page.evaluate(()=>{window.fixturePointerEvents=[];const svg=document.querySelector('svg');for(const type of ['pointerdown','pointermove','pointerup','lostpointercapture'])svg.addEventListener(type,event=>{if(window.fixturePointerEvents.length<24)window.fixturePointerEvents.push({type,target:event.target.tagName,x:event.clientX,y:event.clientY,button:event.button,buttons:event.buttons,id:event.pointerId});},true);});
          await page.mouse.move(box.x+box.width/2,box.y+box.height/2);await page.mouse.down();await page.mouse.move(box.x+box.width/2+18,box.y+box.height/2-9,{steps:4});await page.mouse.up();
          const xInput=page.getByLabel('Left X (mm)',{exact:true}),rect=first.locator('rect');
          assert(Number(await rect.getAttribute('x'))>1);
          await page.waitForFunction(({input,shape})=>Math.abs(Number(input.value)-Number(shape.getAttribute('x')))<.001,{input:await xInput.elementHandle(),shape:await rect.elementHandle()});
          await page.getByText('Needs validation after your edits.',{exact:true}).waitFor();
          await first.focus();const before=Number(await rect.getAttribute('x'));await first.press('ArrowRight');
          await page.waitForFunction(({input,before})=>Math.abs(Number(input.value)-before-1)<.001,{input:await xInput.elementHandle(),before});
          await page.getByLabel('Z rotation (degrees)',{exact:true}).fill('90');await page.getByLabel('Z rotation (degrees)',{exact:true}).press('Tab');
          await page.getByRole('button',{name:'Validate layout',exact:true}).click();
          await page.getByText('Current geometry check: layout valid.',{exact:false}).waitFor();
          assert.equal(state.bodies.at(-1).instances[0].transform.rotation_z_degrees,90);
          await page.getByRole('button',{name:'Duplicate',exact:true}).click();await page.getByRole('heading',{name:'Instances (3/100)',exact:true}).waitFor();
          await page.getByRole('button',{name:'Remove instance',exact:true}).click();
          await page.getByLabel('Plate name',{exact:true}).fill('Browser plate');
          await page.getByRole('button',{name:'Save recipe version',exact:true}).click();await page.getByText('Saved version 1. Source files are unchanged.',{exact:true}).waitFor();
          assert.equal(state.recipes.at(-1).history[0].content.instances.length,2);
          const original=copy(state.recipes.at(-1).history[0]);
          await page.getByLabel('Plate name',{exact:true}).fill('Edited draft');state.conflict=true;
          await page.getByRole('button',{name:'Save recipe version',exact:true}).click();await page.getByText('Plate changed; reload and review before saving',{exact:true}).waitFor();
          assert.equal(await page.getByLabel('Plate name',{exact:true}).inputValue(),'Edited draft');assert.equal(state.recipes.at(-1).history.length,1);
          await page.getByRole('button',{name:'Save recipe version',exact:true}).click();await page.getByText('Saved version 2. Source files are unchanged.',{exact:true}).waitFor();
          assert.deepEqual(state.recipes.at(-1).history[0],original);
          await page.getByLabel('Recipe version',{exact:true}).selectOption('1');await page.getByRole('heading',{name:'Edited draft · version 1',exact:true}).waitFor();
          await page.getByRole('button',{name:'Archive plate',exact:true}).click();await page.getByRole('button',{name:'Restore plate',exact:true}).waitFor();
          assert.equal(await page.getByRole('button',{name:'Save recipe version',exact:true}).count(),0);
          await page.getByRole('button',{name:'Restore plate',exact:true}).click();await page.getByRole('button',{name:'Archive plate',exact:true}).waitFor();
          await clean(page,state);await page.screenshot({path:`/evidence/plate-${engine}-${viewport.width}.png`,fullPage:true});
          results.push({engine,viewport,scenario:'units-quantity-drag-keyboard-rotate-save-conflict-history-archive',status:'passed'});
        }catch(error){
          await page.screenshot({path:`/evidence/failure-${engine}-${viewport.width}.png`,fullPage:true});
          fs.writeFileSync(`/evidence/failure-${engine}-${viewport.width}.html`,await page.content(),{flag:'wx'});
          console.error(JSON.stringify({engine,viewport,errors:state.errors,unexpected:state.unexpected,writes:state.writes,pointers:await page.evaluate(()=>window.fixturePointerEvents)}));throw error;
        }finally{await close();}
      }
      for(const scenario of ['viewer','cancel','unavailable']){
        const viewport={width:390,height:844},{page,state,close}=await prepare(browser,viewport);
        try{
          await page.goto(ORIGIN+(scenario==='viewer'?'/?role=viewer':''));await ready(page);
          if(scenario==='cancel'){
            await page.getByRole('button',{name:'Make Plate',exact:true}).click();state.hold=true;await selectSource(page);
            await page.getByRole('button',{name:'Cancel operation',exact:true}).click();await page.getByText('Operation cancelled.',{exact:true}).waitFor();
            assert.equal(await page.getByRole('button',{name:'Add confirmed instances',exact:true}).count(),0);
            for(const finish of state.held)await finish();state.held=[];
          }else{
            if(scenario==='unavailable')state.sourceState='source_trashed';
            await page.getByRole('button',{name:'Saved fixture v1',exact:true}).click();await page.getByRole('heading',{name:'Saved fixture · version 1',exact:true}).waitFor();
            if(scenario==='viewer'){
              assert.equal(await page.getByRole('button',{name:'Make Plate',exact:true}).count(),0);
              assert.equal(await page.getByRole('button',{name:'Save recipe version',exact:true}).count(),0);
              assert(await page.getByLabel('Left X (mm)',{exact:true}).isDisabled());assert.deepEqual(state.writes,[]);
            }else await page.getByText('Instance 1: Source is in Trash',{exact:true}).waitFor();
          }
          await clean(page,state);results.push({engine,viewport,scenario,status:'passed'});
        }finally{await close();}
      }
    }finally{await browser.close();}
  }
  fs.writeFileSync('/evidence/plate-browser-results.json',JSON.stringify({scope:'isolated real React UI under StrictMode with synthetic API; not native tablet, actual backend integration or consumer qualification',results},null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({passed:results.length}));
})().catch(error=>{console.error(error);process.exitCode=1;});
