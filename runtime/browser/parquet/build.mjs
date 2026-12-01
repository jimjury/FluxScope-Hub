import {build} from 'esbuild';
import {readFile,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';

const dir=new URL('./',import.meta.url),site=new URL('../../site/',dir);
await build({
  absWorkingDir:fileURLToPath(dir),entryPoints:['worker.mjs'],
  outfile:fileURLToPath(new URL('parquet-worker.js',site)),
  bundle:true,minify:true,format:'esm',target:'es2022',legalComments:'inline',
  banner:{js:'/* Bundled browser Parquet reader. Third-party licenses: parquet-licenses.txt */'},
});
const notices=await Promise.all(['hyparquet','hyparquet-compressors','fzstd','hysnappy'].map(async name=>{
  const file=new URL('node_modules/'+name+'/LICENSE',dir);
  return name+'\n'+await readFile(file,'utf8');
}));
await writeFile(new URL('parquet-licenses.txt',site),notices.join('\n---\n\n'));
