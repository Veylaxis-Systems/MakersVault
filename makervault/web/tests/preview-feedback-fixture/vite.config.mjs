import {fileURLToPath} from 'node:url';
import {occtCspPlugin} from '../../build/occt-csp.mjs';
export default {
  root:fileURLToPath(new URL('.',import.meta.url)),
  css:{postcss:fileURLToPath(new URL('../../',import.meta.url))},
  plugins:[occtCspPlugin()], worker:{format:'es',plugins:()=>[occtCspPlugin()]},
  build:{outDir:'/tmp/makersvault-preview-feedback/site',emptyOutDir:false},
};
