import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

function unpack(bytes, Type) {
  const input=atob(bytes);
  const view=new Uint8Array(input.length);
  for(let i=0;i<input.length;i++) view[i]=input.charCodeAt(i);
  return new Type(view.buffer);
}

function surface(color,metalness=.08,roughness=.46) {
  return new THREE.MeshStandardMaterial({color,metalness,roughness});
}

function mesh(parent,shape,material,x=0,y=0,z=0) {
  const m=new THREE.Mesh(shape,material);
  m.position.set(x,y,z);
  m.castShadow=m.receiveShadow=true;
  parent.add(m);
  return m;
}

function table(scene) {
  const canvas=document.createElement('canvas');
  canvas.width=canvas.height=1536;
  const ctx=canvas.getContext('2d');
  ctx.fillStyle='#edf0ee';
  ctx.fillRect(0,0,1536,1536);
  for(let i=0;i<=32;i++){
    const t=i*48;
    ctx.fillStyle=i%4?'#d6dfdb':'#c5ceca';
    ctx.fillRect(0,t,1536,1.6);
    ctx.fillRect(t,0,1.6,1536);
    for(let j=0;j<=8;j++){
      if(i%4)continue;
      ctx.fillStyle='#9aaea7';
      ctx.fillRect(t-5,j*192-1,10,2);
      ctx.fillRect(t-1,j*192-5,2,10);
    }
  }
  const map=new THREE.CanvasTexture(canvas);
  map.colorSpace=THREE.SRGBColorSpace;
  map.anisotropy=4;
  mesh(scene,new RoundedBoxGeometry(.8,.8,.05,3,.006),surface(0xb2bfbe),0,0,.774);
  const top=mesh(scene,new THREE.PlaneGeometry(.79,.79),new THREE.MeshStandardMaterial({map,roughness:.85,color:0xdde4e5}),0,0,.8);
  top.castShadow=false;
  const dark=surface(0x39484b,.45);
  mesh(scene,new RoundedBoxGeometry(.763,.763,.043,3,.008),dark,0,0,.735);
  for (const x of [-.343,.343]) for(const y of [-.343,.343]){
    const leg=mesh(scene,new THREE.CylinderGeometry(.026,.026,.72,32),dark,x,y,.36);
    leg.rotation.x=Math.PI/2;
  }
  mesh(scene,new RoundedBoxGeometry(.25,.28,.912,5,.024),dark,-.56,0,.456);
  mesh(scene,new RoundedBoxGeometry(.26,.29,.026,5,.009),surface(0x708084),-.56,0,.899);
  mesh(scene,new THREE.PlaneGeometry(18,18),surface(0xd5dedf,0,.97),0,0,.001).castShadow=false;
}

export function buildModel(shape) {
  const robot=new THREE.Group();
  const links=shape.bodies.map(()=>new THREE.Group());
  robot.add(...links);
  const materials=new Map();
  function addMesh(item) {
    const positions=Float32Array.from(unpack(item.points,Int16Array),v=>v/shape.units);
    const geom=new THREE.BufferGeometry();
    geom.setAttribute('position',new THREE.BufferAttribute(positions,3));
    geom.setIndex(new THREE.BufferAttribute(unpack(item.faces,Uint16Array),1));
    geom.computeVertexNormals();
    const [r,g,b]=item.color;
    const color=r>220&&g>220&&b>220?0xf7fafb:r===g&&g===b?0x2c3c40:(r<<16)+(g<<8)+b;
    if(!materials.has(color)) materials.set(color,surface(color,.21,.36));
    mesh(links[item.link],geom,materials.get(color));
  }
  shape.meshes.forEach(addMesh);
  const colors=[0xf03b2b,0x11965e];
  const shadows=[];
  const fade=document.createElement('canvas');
  fade.width=fade.height=96;
  const c=fade.getContext('2d'),g=c.createRadialGradient(48,48,0,48,48,48);
  g.addColorStop(0,'#10221dee'); g.addColorStop(.55,'#10221d88'); g.addColorStop(1,'#10221d00');
  c.fillStyle=g;
  c.fillRect(0,0,96,96);
  const shadowMap=new THREE.CanvasTexture(fade);
  for(const [i,size] of shape.cubes.entries()) {
    mesh(links.at(i-2),new RoundedBoxGeometry(...size.map(n=>2*n),4,.00115),surface(colors[i],.025,.34));
    const sm=new THREE.MeshBasicMaterial({map:shadowMap,transparent:true,depthWrite:false});
    const shadow=mesh(robot,new THREE.PlaneGeometry(.095,.095),sm);
    shadow.castShadow=shadow.receiveShadow=false;
    shadows.push(shadow);
  }
  function setFrame(values,frame,top) {
    // Cut away the wrist in plan view so both fingers and blocks stay visible.
    for(const [i,obj] of links.entries())obj.visible=!top || i>=links.length-4;
    let offset=frame*links.length*7;
    for (const obj of links) {
      obj.position.fromArray(values,offset);
      obj.quaternion.fromArray(values,offset+3).normalize();
      offset+=7;
    }
    shadows.forEach((s,i)=>{
      const p=links.at(i-2).position;
      s.position.set(p.x,p.y,.8001);
      s.material.opacity=Math.min(.62,.62*Math.exp(-26*(p.z-.8-shape.cubes[i][2])));
    });
  }
  return {robot,setFrame,addMesh};
}

export function illuminate(scene) {
  scene.add(new THREE.HemisphereLight(0xffffff,0xc8dbed,1.55));
  const sun=new THREE.DirectionalLight(0xfff8f0,1.93);
  sun.position.set(1.4,-1.75,3.4);
  sun.target.position.set(-.15,0,.86);
  sun.castShadow=true;
  sun.shadow.mapSize.set(1024,1024);
  Object.assign(sun.shadow.camera,{left:-.74,right:.74,bottom:-.73,top:.73,near:.5,far:6.0});
  sun.shadow.bias=-.0002;
  sun.shadow.normalBias=.00065;
  scene.add(sun,sun.target);
  const rim=new THREE.DirectionalLight(0xe3f6ff,1.5);
  rim.position.set(-1.8,1.8,1.5);
  scene.add(rim);
  const soft=new THREE.DirectionalLight(0xffffff,.42);
  soft.position.set(.4,2,.5);
  scene.add(soft);
}

const presets={
  detail:{aim:[0,0,.9],dir:[.38,-1,.32],height:.325},
  wide:{aim:[-.24,0,1.132],dir:[.53,-1,.31],height:1.1},
  top:{aim:[0,0,.81],dir:[.001,-.005,1],height:.34}
};

export function createScene(canvas,geometry) {
  const context=canvas.getContext('webgl2',{alpha:false,antialias:true,preserveDrawingBuffer:true});
  if(!context) return null;
  const renderer=new THREE.WebGLRenderer({canvas,context,antialias:true,preserveDrawingBuffer:true});
  renderer.setPixelRatio(Math.min(2,window.devicePixelRatio));
  renderer.shadowMap.enabled=true;
  renderer.shadowMap.type=THREE.PCFSoftShadowMap;
  renderer.setClearColor(0xd6dedd);
  const scene=new THREE.Scene();
  scene.fog=new THREE.Fog(0xd6dedd,2.7,6);
  table(scene);
  illuminate(scene);
  const {robot,setFrame,addMesh}=buildModel(geometry);
  scene.add(robot);
  const camera=new THREE.PerspectiveCamera(32,1,.016,12);
  camera.up.set(0,0,1);
  const ctrl=new OrbitControls(camera,canvas);
  ctrl.minDistance=.16;
  ctrl.maxDistance=3.7;
  ctrl.maxPolarAngle=Math.PI*.495;
  ctrl.zoomSpeed=.87;
  ctrl.enablePan=true;
  ctrl.screenSpacePanning=true;
  ctrl.rotateSpeed=.76;
  const cache=new WeakMap();
  let current=null, frames=[], sides=[], width=0, height=0, preset='detail', dirty=false, custom=false;
  function draw() {
    if(!current || !width || !height || context.isContextLost())return;
    renderer.setScissorTest(true);
    for(const [i,side] of sides.entries()) {
      const track=current.tracks[side], frame=frames[side];
      if(!cache.has(track))cache.set(track,unpack(track.poses,Float32Array));
      setFrame(cache.get(track),frame,preset==='top');
      const start=Math.round(i*width/sides.length),end=Math.round((i+1)*width/sides.length);
      renderer.setViewport(start,0,end-start,height);
      renderer.setScissor(start,0,end-start,height);
      renderer.render(scene,camera);
    }
    renderer.setScissorTest(false);
  }
  function reset(name) {
    preset=name;
    const p=presets[name];
    ctrl.target.set(...p.aim);
    const distance=p.height/2/Math.tan(camera.fov*Math.PI/360)/Math.min(1,camera.aspect/(name==='wide'?.94:.74));
    camera.position.set(...p.dir).setLength(distance).add(ctrl.target);
    camera.zoom=1;
    camera.updateProjectionMatrix();
    ctrl.update();
    custom=false;
    draw();
  }
  function resize() {
    if (!sides.length) return;
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w || !h)return;
    const aspect=w/sides.length/h;
    if(width===w && height===h && camera.aspect===aspect)return;
    width=w;
    height=h;
    renderer.setSize(width,height,false);
    camera.aspect=aspect;
    camera.updateProjectionMatrix();
    if(custom)draw(); else reset(preset);
  }
  const observer=new ResizeObserver(resize);
  observer.observe(canvas);
  ctrl.addEventListener('change',()=>{
    custom=true;
    if(!dirty) requestAnimationFrame(()=>{dirty=false;draw()});
    dirty=true;
  });
  return {
    addMeshes(items){items.forEach(addMesh)},
    replaceArm(items){
      for(const link of robot.children.slice(0,8)){
        for(const part of link.children)part.geometry.dispose();
        link.clear();
      }
      items.forEach(addMesh);
      draw();
    },
    show(c,idx,visible){
      const changed=sides.length!==visible.length;
      frames=idx;
      current=c;
      sides=visible;
      if(changed || !width)resize(); else draw();
    },
    reset,
    pose(){
      return [...camera.position.toArray(),...ctrl.target.toArray()].map(v=>v.toFixed(5)).join(',');
    },
    restore(raw){
      const values=raw.split(',').map(Number);
      if(values.length!==6 || !values.every(v=>Number.isFinite(v)&&Math.abs(v)<8))return;
      const distance=new THREE.Vector3().fromArray(values).distanceTo(new THREE.Vector3().fromArray(values,3));
      if(distance<.159 || distance>3.71)return;
      camera.position.fromArray(values);
      ctrl.target.fromArray(values,3);
      ctrl.update();
      custom=true;
      draw();
    },
    zoom(scale){
      const delta=camera.position.clone().sub(ctrl.target);
      camera.position.copy(ctrl.target).add(delta.multiplyScalar(scale));
      ctrl.update();
      draw();
    }
  };
}
