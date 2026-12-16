import {build} from 'esbuild';
import {readFile, writeFile} from 'node:fs/promises';
import {gzipSync} from 'node:zlib';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {basename} from 'node:path';

const cwd = fileURLToPath(new URL('.', import.meta.url));
const output = new URL('../../vibe/cli/robo/orbit.js.gz', import.meta.url);
const licenses = await Promise.all(['three','fflate','diff'].map(async name=>{
  const license=await readFile(new URL('node_modules/'+name+'/LICENSE',import.meta.url),'utf8');
  return name+'\n'+license.trim();
}));
export async function player(split=false,entry='main.js'){
  const result=await build({
    absWorkingDir:cwd,entryPoints:[entry],bundle:true,write:false,
    format:split?'esm':'iife',splitting:split,outdir:'dist',chunkNames:'viewer-[hash]',
    minify:true,target:'es2022',legalComments:'none',
    banner:{js:'/*!\n'+licenses.join('\n\n')+'\n*/'}
  });
  const files={};
  for(const file of result.outputFiles){
    // GLSL template literals can carry trailing whitespace into the published HTML.
    const code=file.text.replace(/[ \t]+$/gm,'');
    if(/<\/script/i.test(code)||code.includes('<!--ROBODATA-->'))throw Error('Unexpected HTML in script');
    files[basename(file.path)]=code;
  }
  return files;
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
  if(process.argv.includes('--studio')){
    await writeFile(new URL('studio.js.gz',output),gzipSync((await player(false,'studio.js'))['studio.js'],{level:9}));
  }else await writeFile(output,gzipSync((await player())['main.js'],{level:9}));
}
