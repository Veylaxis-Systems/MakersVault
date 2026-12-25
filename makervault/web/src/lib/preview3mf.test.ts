import { describe, expect, it } from "vitest";
import { strToU8, zipSync } from "fflate";
import { parse3mf } from "./preview3mf";
import { type PreviewLimits } from "./previewTypes";

const limits: PreviewLimits = {maxBytes:16*1024**2,maxExpandedBytes:64*1024**2,maxEntries:256,maxMemoryBytes:128*1024**2,maxTriangles:100_000};
const mesh = '<mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="1" z="0"/></vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh>';
const model = (resources: string,build='<item objectid="1"/>',unit='millimeter') => `<model unit="${unit}" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06"><resources>${resources}</resources><build>${build}</build></model>`;
const object = (id:string,content=mesh) => `<object id="${id}">${content}</object>`;
const pack = (xml:string, extras:Record<string,string>={}) => zipSync(Object.fromEntries(Object.entries({'3D/3dmodel.model':xml,...extras}).map(([key,value])=>[key,strToU8(value)]))).buffer as ArrayBuffer;

describe("bounded 3MF previews",()=>{
  it("renders every object with its own local vertex indices and build transform",()=>{
    const geometry=parse3mf(pack(model(object('1')+object('2'),'<item objectid="1"/><item objectid="2" transform="1 0 0 0 1 0 0 0 1 10 20 30"/>')),limits);
    expect(geometry.triangleCount).toBe(2);
    expect([...geometry.indices]).toEqual([0,1,2,3,4,5]);
    expect([...geometry.positions.slice(9)]).toEqual([10,20,30,11,20,30,10,21,30]);
  });
  it("follows Bambu-style external component parts and nested placement",()=>{
    const root=model(object('1','<components><component objectid="9" p:path="/3D/Objects/object.model" transform="1 0 0 0 1 0 0 0 1 2 0 0"/></components>'),'<item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 3 0"/>');
    const geometry=parse3mf(pack(root,{'3D/Objects/object.model':model(object('9'),'')}),limits);
    expect([...geometry.positions]).toEqual([2,3,0,3,3,0,2,4,0]);
  });
  it("converts units and honors the package root relationship",()=>{
    const rels='<Relationships><Relationship Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" Target="/3D/custom.model"/></Relationships>';
    const geometry=parse3mf(pack(model(object('1')),{ '_rels/.rels':rels,'3D/custom.model':model(object('1'),undefined,'inch')}),limits);
    expect(geometry.triangleCount).toBe(1);expect(geometry.positions[3]).toBeCloseTo(25.4);
  });
  it("resolves URI-encoded component names within the archive",()=>{
    const root=model(object('1','<components><component objectid="9" p:path="/3D/part%20name.model"/></components>'));
    expect(parse3mf(pack(root,{'3D/part name.model':model(object('9'),'')}),limits).triangleCount).toBe(1);
  });
  it("accepts valid attribute whitespace and namespaced geometry",()=>{
    const xml=model(object('1')).replace(/<(\/?)(vertex|triangle)(?=[\s/>])/g,'<$1m:$2').replace('<model ', '<model xmlns:m="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" ').replace('x="0"','x = "0"');
    expect(parse3mf(pack(xml),limits).triangleCount).toBe(1);
  });
  it("handles a mesh exceeding JavaScript's function-argument limit",()=>{
    const vertices=Array.from({length:60_000},(_,i)=>`<vertex x="${i%3}" y="${i%2}" z="${i%5}"/>`).join('');
    const triangles=Array.from({length:20_000},(_,i)=>`<triangle v1="${i*3}" v2="${i*3+1}" v3="${i*3+2}"/>`).join('');
    const geometry=parse3mf(pack(model(object('1',`<mesh><vertices>${vertices}</vertices><triangles>${triangles}</triangles></mesh>`))),limits);
    expect(geometry.triangleCount).toBe(20_000);expect(geometry.positions.length).toBe(180_000);
  });
  it.each([
    ['missing coordinate',model(object('1',mesh.replace(' x="0"','')))],
    ['nonfinite coordinate',model(object('1',mesh.replace('x="0"','x="1e999"')))],
    ['nondecimal coordinate',model(object('1',mesh.replace('x="0"','x="0x10"')))],
    ['text outside root','junk'+model(object('1'))],
    ['invalid entity',model(object('1')).replace('unit="millimeter"','unit="milli&meter"')],
    ['encoded traversal',model(object('1','<components><component objectid="9" p:path="/%2e%2e/part.model"/></components>'))],
    ['invalid index',model(object('1',mesh.replace('v3="2"','v3="90"')))],
    ['missing part',model(object('1','<components><component objectid="9" p:path="/missing.model"/></components>'))],
    ['cycle',model(object('1','<components><component objectid="1"/></components>'))],
    ['external reference',model(object('1','<components><component objectid="9" p:path="https://example.com/part.model"/></components>'))],
    ['DTD','<!DOCTYPE model SYSTEM "https://example.com/model">'+model(object('1'))],
    ['unbalanced XML',model(object('1')).replace('</resources>','</mesh>')],
    ['duplicate ID',model(object('1')+object('1'))],
    ['invalid transform',model(object('1'),'<item objectid="1" transform="1 2"/>')],
  ])("rejects %s",(_label,xml)=>expect(()=>parse3mf(pack(xml),limits)).toThrow());
  it("checks declared expansion and entry count before inflating",()=>{
    const input=pack(model(object('1')),{'Metadata/huge.txt':'0'.repeat(5000)});
    expect(()=>parse3mf(input,{...limits,maxExpandedBytes:1000})).toThrow(/expanded/);
    expect(()=>parse3mf(input,{...limits,maxEntries:1})).toThrow(/entry/);
  });
  it("bounds duplicated instances and retained geometry memory",()=>{
    const input=pack(model(object('1'),'<item objectid="1"/><item objectid="1"/>'));
    expect(()=>parse3mf(input,{...limits,maxTriangles:1})).toThrow(/instances/);
    expect(()=>parse3mf(input,{...limits,maxMemoryBytes:100})).toThrow(/memory/);
  });
});
