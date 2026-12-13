import {build} from 'esbuild';
import {readFile, writeFile} from 'node:fs/promises';
import {gzipSync} from 'node:zlib';
import {fileURLToPath} from 'node:url';

const cwd = fileURLToPath(new URL('.', import.meta.url));
const output = new URL('../../vibe/cli/robo/orbit.js.gz', import.meta.url);
const licenses = await Promise.all(['three','fflate','diff'].map(async name=>{
  const license=await readFile(new URL('node_modules/'+name+'/LICENSE',import.meta.url),'utf8');
  return name+'\n'+license.trim();
}));
const result = await build({
  absWorkingDir: cwd, entryPoints: ['main.js'], format: 'iife', bundle: true, write: false,
  minify: true, target: 'es2022', legalComments: 'none',
  banner: {js: '/*!\n'+licenses.join('\n\n')+'\n*/'}
});
// GLSL template literals can carry trailing whitespace into the published HTML.
const code = result.outputFiles[0].text.replace(/[ \t]+$/gm, '');
if (/<\/script/i.test(code) || code.includes('<!--ROBODATA-->')) throw new Error('Unexpected HTML in script');
await writeFile(output, gzipSync(code, {level:9}));
