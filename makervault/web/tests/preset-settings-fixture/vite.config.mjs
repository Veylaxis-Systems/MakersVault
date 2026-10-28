import {fileURLToPath} from 'node:url';
export default {
  root: fileURLToPath(new URL('.', import.meta.url)),
  css: {postcss: fileURLToPath(new URL('../../', import.meta.url))},
  build: {outDir: '/out/site', emptyOutDir: false},
};
