declare module "virtual:makersvault-occt" {
  const factory: (options: {wasmBinary:Uint8Array;maxMemoryBytes:number;maxOutputValues:number;print:()=>void;printErr:()=>void}) => Promise<{
    ReadStepFile: (data:Uint8Array,options:Record<string,string|number>) => {
      success:boolean;meshes:{attributes:{position:{array:number[]}};index:{array:number[]}}[];
    };
  }>;
  export default factory;
}
