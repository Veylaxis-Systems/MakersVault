import {fileURLToPath} from 'node:url';
import {occtCspPlugin} from '../../build/occt-csp.mjs';
export default {
  worker:{format:'es',plugins:()=>[occtCspPlugin()]},
  root: fileURLToPath(new URL('.', import.meta.url)),
  css: {postcss: fileURLToPath(new URL('../../', import.meta.url))},
  build: {outDir: '/tmp/makersvault-project-feedback/site', emptyOutDir: false},
};
