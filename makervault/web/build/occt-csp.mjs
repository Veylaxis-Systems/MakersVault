import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';

// The pinned upstream glue JIT-compiles these two binding adapters. Equivalent
// ordinary closures keep our existing CSP (no JS unsafe-eval). The WASM binary
// and CAD implementation are unchanged; runtime memory limits are handled separately.
// Fail the build if upstream bytes change: an upgrade requires explicit review.
export function patchOcctGlue(source) {
  if (createHash('sha256').update(source).digest('hex') !== '3fb44ce11d00611f9b3f3c5775d520ebab48930c1f08279b7b1316f05f0d3379') {
    throw new Error('OCCT glue identity changed; review the CSP-compatible adapters before building');
  }
  const replaceSection = (start, end, replacement) => {
    const from=source.indexOf(start), to=source.indexOf(end,from+start.length);
    if (from<0 || to<0) throw new Error('Expected OCCT glue section missing');
    source=source.slice(0,from)+replacement+source.slice(to);
  };
  replaceSection('function craftInvokerFunction(', 'var ensureOverloadTable=', `
function craftInvokerFunction(humanName,argTypes,classType,cppInvokerFunc,cppTargetFunc,isAsync) {
  if (isAsync || argTypes.length<2) throwBindingError('Unsupported OCCT binding signature');
  var method=argTypes[1]!==null && classType!==null;
  var needsStack=usesDestructorStack(argTypes);
  return createNamedFunction(humanName,function() {
    if(arguments.length!==argTypes.length-2) throwBindingError('Incorrect OCCT argument count');
    var destructors=needsStack?[]:null, wired=[cppTargetFunc], owned=[];
    try {
      if(method) { var value=argTypes[1].toWireType(destructors,this); wired.push(value); owned.push([argTypes[1],value]); }
      for(var i=2;i<argTypes.length;i++) {
        var value=argTypes[i].toWireType(destructors,arguments[i-2]);
        wired.push(value); owned.push([argTypes[i],value]);
      }
      var result=cppInvokerFunc.apply(null,wired);
    } finally {
      if(needsStack) runDestructors(destructors);
      else for(var pair of owned) if(pair[0].destructorFunction) pair[0].destructorFunction(pair[1]);
    }
    if(argTypes[0].name!=='void') return argTypes[0].fromWireType(result);
  });
}
`);
  replaceSection('var __emval_get_method_caller=', 'var __emval_get_property=', `
var __emval_get_method_caller=(argCount,argTypes,kind)=>{
  var types=emval_lookupTypes(argCount,argTypes), retType=types.shift();
  if(kind!==0 && kind!==1) throwBindingError('Unsupported OCCT method binding');
  return emval_addMethodCaller(function(obj,func,destructorsRef,args){
    var values=[], offset=0;
    for(var type of types) { values.push(type.readValueFromPointer(args+offset)); offset+=type.argPackAdvance; }
    var result=kind===1?Reflect.construct(func,values):func.apply(obj,values);
    if(!retType.isVoid) return emval_returnValue(retType,destructorsRef,result);
  });
};
`);
  source=source.replace('getHeapMax=()=>2147483648','getHeapMax=()=>Math.min(268435456,Module["maxMemoryBytes"]||268435456)');
  source=source.replace('var __emval_set_property=(handle,key,value)=>{',
    'var previewOutputWrites=0;var __emval_set_property=(handle,key,value)=>{if(++previewOutputWrites>(Module["maxOutputValues"]||1000000))throw new Error("makersvault_step_memory_budget");');
  if (source.includes('newFunc(Function,') || /\beval\s*\(/.test(source)) throw new Error('Unexpected dynamic OCCT execution remains');
  return source;
}

export function occtCspPlugin() {
  const id='virtual:makersvault-occt';
  return {name:'makersvault-occt-csp',
    resolveId(source) { if(source===id) return '\0'+id; },
    load(source) {
      if(source!=='\0'+id) return;
      const require=createRequire(import.meta.url);
      return patchOcctGlue(readFileSync(require.resolve('occt-import-js'),'utf8'))+'\nexport default occtimportjs;\n';
    },
    generateBundle() {
      const require=createRequire(import.meta.url);
      for(const name of ['license.occt-import-js.txt','license.occt.txt']) {
        this.emitFile({type:'asset',fileName:`licenses/${name}`,source:readFileSync(require.resolve(`occt-import-js/dist/${name}`),'utf8')});
      }
    },
  };
}
