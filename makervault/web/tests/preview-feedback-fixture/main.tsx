import React from "react";
import {createRoot} from "react-dom/client";
import {createPreviewJob, type PreviewJobHandle, type PreviewGeometry} from "../../src/lib/previewJobs";
import ModelViewer from "../../src/ui/ModelViewer";
import "../../src/index.css";

let active:PreviewJobHandle<PreviewGeometry>|null=null;
// Run from the served module, not DevTools evaluation (which may bypass CSP).
let evalBlocked=false;
try { Function("return 1")(); } catch { evalBlocked=true; }
Object.assign(window, {
  fixtureEvalBlocked:evalBlocked,
  async previewFixture(url:string,ext:string,detail=true) {
    try {
      active=await createPreviewJob({url,ext,detail,width:240,height:180,mode:"geometry"});
      const geometry=await active.promise;
      const bounds=[Infinity,Infinity,Infinity,-Infinity,-Infinity,-Infinity];
      geometry.positions.forEach((value,index)=>{bounds[index%3]=Math.min(bounds[index%3],value);bounds[index%3+3]=Math.max(bounds[index%3+3],value);});
      return {ok:true,triangles:geometry.triangleCount,bounds,finite:[...geometry.normals].every(Number.isFinite)};
    } catch(error) {return {ok:false,reason:(error as {reason?:string}).reason,message:String(error)};}
  },
  cancelPreviewFixture() {active?.cancel();},
});
createRoot(document.getElementById("root")!).render(<main>
  <h1>Isolated previews</h1>
  {new URLSearchParams(location.search).has("viewer") && <div style={{width:600,height:400}}><ModelViewer url="/model/cube.step" ext="step" theme="dark" /></div>}
</main>);
