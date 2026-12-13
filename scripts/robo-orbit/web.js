import {gunzipSync} from 'fflate';
import {hydrate} from './release.js';

export function unpackStudy(data){
  if(!data.packed)return data;
  const {packed,...core}=data;
  const bytes=Uint8Array.from(atob(packed),c=>c.charCodeAt(0));
  return {...core,...JSON.parse(new TextDecoder().decode(gunzipSync(bytes)))};
}

export function unpackPoses({stride,frames}){
  return frames.map(encoded=>{
    const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
    if(!Number.isInteger(stride)||stride<=0||bytes.length%stride)throw Error('Invalid pose data');
    for(let i=stride;i<bytes.length;i++)bytes[i]^=bytes[i-stride];
    let raw='';
    for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
    return btoa(raw);
  });
}

export function localizeStatus(zh){
  const status=document.getElementById('loadStatus');
  if(!status)return;
  status.querySelector('span').textContent=zh?(status.dataset.zh||'正在加载回放…'):(status.dataset.en||'Loading replay…');
  document.getElementById('loadRetry').textContent=zh?'重试':'Retry';
}

// Only the hosted page supplies this manifest. Each resource is a compressed
// JSON fragment from the offline artifact, named by a digest of its bytes.
export function createLoader(assets,scene,language,sweep){
  const cache=new Map(), attached=new Set();
  const status=document.getElementById('loadStatus');
  const retry=document.getElementById('loadRetry');
  let latest=0;

  async function read(key){
    const file=assets[key];
    if(!/^[a-f0-9]{16}\.bin$/.test(file))throw Error('Missing replay asset');
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),90000);
    try{
      const response=await fetch(file,{signal:controller.signal});
      if(!response.ok)throw Error('Missing replay data');
      if(!response.body || typeof DecompressionStream!=='function'){
        const compressed=new Uint8Array(await response.arrayBuffer());
        return JSON.parse(new TextDecoder().decode(gunzipSync(compressed)));
      }
      const stream=response.body.pipeThrough(new DecompressionStream('gzip'));
      return await new Response(stream).json();
    }finally{clearTimeout(timer)}
  }
  function get(key){
    if(!cache.has(key))cache.set(key,read(key)
      .then(value=>/^poses-\d+$/.test(key)?unpackPoses(value):value)
      .catch(error=>{cache.delete(key);throw error}));
    return cache.get(key);
  }
  function message(en,zh,retryLoad){
    status.hidden=false;
    status.dataset.en=en;
    status.dataset.zh=zh;
    localizeStatus(language());
    retry.hidden=!retryLoad;
    retry.onclick=retryLoad||(()=>location.reload());
  }
  async function fullArm(token){
    message('Loading full detail…','正在加载完整网格…');
    try{
      const layers=await Promise.all(Array.from({length:8},(_,i)=>get('arm'+i)));
      if(token!==latest)return;
      scene.replaceArm(layers.flat());
      attached.add('full');
      status.hidden=true;
    }catch{
      // A retry must preserve playback, zoom and the selected moment.
      if(token===latest)message('Showing reduced detail','已显示简化网格',()=>fullArm(token));
    }
  }
  async function load(c,view,show){
    const token=++latest;
    const samples=view==='samples';
    const type=samples?'camera-':'poses-';
    const key=type+c.seed;
    const extra=c.grid?[type+'release-'+c.release.mm]:[];
    const pieces=samples?[]:['hand','overview'];
    const needed=pieces.filter(name=>!attached.has(name));
    message('Loading replay…','正在加载回放…');
    let values;
    try{
      values=await Promise.all([get(key),...extra.map(get),...needed.map(get)]);
    }catch{
      if(token!==latest)return;
      message('Could not load replay','回放加载失败',()=>load(c,view,show));
      return;
    }
    if(token!==latest)return;
    const [tracks,...parts]=values;
    const field=samples?'samples':'poses';
    c.tracks[0][field]=tracks[0];
    if(c.grid)hydrate(sweep,c,samples,parts.shift());
    else c.tracks[1][field]=tracks[1];
    parts.forEach((meshes,i)=>{
      scene.addMeshes(meshes);
      attached.add(needed[i]);
    });
    status.hidden=true;
    document.getElementById('preview').hidden=true;
    document.body.removeAttribute('data-waiting');
    show();
    if(view==='wide'&&!attached.has('full'))await fullArm(token);
  }
  return load;
}
