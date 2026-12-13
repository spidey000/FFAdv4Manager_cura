/* Read-only live view using the SAME deposited-bead geometry as the layer viewer. */
import * as THREE from "three";
import {OrbitControls} from "three/examples/jsm/controls/OrbitControls.js";
import {buildSegmentData} from "./viewer/ad4-three-slicer/core/toolpath_segments.mjs";
import {ROLE} from "./viewer/ad4-three-slicer/core/toolpath_encoding.mjs";
import {makeToolpath} from "./viewer/ad4-three-slicer/scene/toolpath_mesh.mjs";

const LINE_WIDTH=0.42;
// Must match the server's hard limit: never accept a partially sampled path.
const MAX_LIVE_SEGMENTS=500000;

export function createLiveRenderer(container){
 const scene=new THREE.Scene();scene.background=new THREE.Color(0x10181c);
 const camera=new THREE.PerspectiveCamera(45,1,.1,3000);camera.up.set(0,1,0);
 const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false});
 renderer.setPixelRatio(Math.min(devicePixelRatio||1,2));container.append(renderer.domElement);
 renderer.domElement.setAttribute("aria-label","Current print toolpath viewed from the right wall");
 const controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=true;
 const grid=new THREE.GridHelper(220,22,0x47605b,0x22342f);scene.add(grid);
 const plate=new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([
  new THREE.Vector3(-110,0,-100),new THREE.Vector3(110,0,-100),new THREE.Vector3(110,0,100),new THREE.Vector3(-110,0,100)]),new THREE.LineBasicMaterial({color:0x79978c}));scene.add(plate);
 const nozzleGeometry=new THREE.ConeGeometry(4,12,18);
 nozzleGeometry.rotateZ(Math.PI);nozzleGeometry.translate(0,6,0);
 const marker=new THREE.Mesh(nozzleGeometry,new THREE.MeshBasicMaterial({color:0xff3344,depthTest:false,depthWrite:false}));
 marker.renderOrder=20;marker.visible=false;scene.add(marker);
 let toolpath=null,pendingMesh=null,layerCount=0,disposed=false,raf=null,center=new THREE.Vector3(0,30,0),viewDistance=350;
 const render=()=>renderer.render(scene,camera);
 const reset=()=>{controls.target.copy(center);camera.position.copy(center).add(new THREE.Vector3(viewDistance,viewDistance*.4,0));controls.update();render()};
 function resize(){const r=container.getBoundingClientRect();if(!r.width||!r.height)return;renderer.setSize(r.width,r.height,false);camera.aspect=r.width/r.height;camera.updateProjectionMatrix();render()}
 const observer=new ResizeObserver(resize);observer.observe(container);
 function clear(){
  if(pendingMesh){scene.remove(pendingMesh);pendingMesh.material.dispose();pendingMesh=null}
  if(toolpath){scene.remove(toolpath.mesh);toolpath.dispose();toolpath=null}
  layerCount=0;marker.visible=false
 }
 function load(data){
  clear();
  if(!data?.preview_available||!Array.isArray(data.layers)||!data.layers.length)
   throw Error("No complete deposited toolpath available");
  if(!Number.isSafeInteger(data.segment_count)||data.segment_count<1||data.segment_count>MAX_LIVE_SEGMENTS||
     data.rendered_segment_count!==data.segment_count||data.layer_total!==data.layers.length)
   throw Error("Incomplete or oversized deposited toolpath rejected");
  let converted=0;
  const layers=data.layers.map(layer=>{
   const segments=layer.segments;
   if(!Number.isFinite(layer.z)||!Array.isArray(segments)||segments.length%6)
    throw Error("Invalid live toolpath segments");
   const count=segments.length/6;
   converted+=count;
   if(converted>data.segment_count)throw Error("Live toolpath segment count mismatch");
   const paths=new Float32Array(count*8),widths=new Float32Array(count);
   widths.fill(LINE_WIDTH);
   for(let s=0;s<count;s++){
    const i=s*6,j=s*8;
    for(let n=0;n<6;n++)if(!Number.isFinite(segments[i+n]))throw Error("Non-finite live toolpath coordinate");
    for(let n=0;n<3;n++)paths[j+n]=segments[i+n];
    paths[j+3]=ROLE.WALL;
    for(let n=0;n<3;n++)paths[j+4+n]=segments[i+3+n];
    paths[j+7]=ROLE.WALL;
   }
   return {z:layer.z,paths,widths};
  });
  if(converted!==data.segment_count)throw Error("Live toolpath segment count mismatch");
  const geometry=buildSegmentData(layers,LINE_WIDTH);
  if(geometry.hasNaN||geometry.nSeg!==data.segment_count)throw Error("Live toolpath geometry is incomplete");
  const next=makeToolpath(THREE,geometry,{lod:false});
  next.mesh.rotation.x=-Math.PI/2;scene.add(next.mesh);
  // Reuse the exact deposited-bead geometry. Only the estimated completed
  // layers are opaque; the current layer and all future layers remain visible
  // as a transparent plan. Never claim a precise within-layer completion.
  const material=next.mesh.material.clone();
  const opaque='fragColor = vec4(vColor * (0.55 + 0.45 * lambert), 1.0);';
  if(!material.fragmentShader.includes(opaque)){
   material.dispose();scene.remove(next.mesh);next.dispose();throw Error('Live bead shader changed')
  }
  material.fragmentShader=material.fragmentShader.replace(opaque,
   'fragColor = vec4(vec3(0.72) * (0.55 + 0.45 * lambert), 0.28);');
  material.transparent=true;material.depthWrite=false;
  pendingMesh=new THREE.Mesh(next.mesh.geometry,material);
  pendingMesh.rotation.copy(next.mesh.rotation);pendingMesh.frustumCulled=false;
  pendingMesh.renderOrder=1;scene.add(pendingMesh);
  toolpath=next;layerCount=layers.length;
  const box=geometry.bbox;
  if(box){
   center.set((box.min[0]+box.max[0])/2,(box.min[2]+box.max[2])/2,-(box.min[1]+box.max[1])/2);
   viewDistance=Math.max(55,1.8*Math.max(box.max[0]-box.min[0],box.max[1]-box.min[1],box.max[2]-box.min[2]));
  }
  reset();update({layer_current:null,position:{}});
 }
 function update(state){
  if(toolpath){
   const number=state.layer_current;
   const firstPending=Number.isInteger(number)&&number>=1&&number<=layerCount?number-1:0;
   toolpath.mesh.material.uniforms.uLayerHi.value=firstPending-1;
   pendingMesh.material.uniforms.uLayerLo.value=firstPending;
  }
  const p=Object.fromEntries(Object.entries(state.position||{}).map(([k,v])=>[k.toUpperCase(),v]));
  marker.visible=state.active===true&&!state.status?.stale&&[p.X,p.Y,p.Z].every(Number.isFinite);
  if(marker.visible)marker.position.set(p.X,p.Z,-p.Y);
  render();
 }
 function animate(){if(disposed)return;
  if(!document.hidden&&container.isConnected&&container.getClientRects().length){controls.update();render()}
  raf=requestAnimationFrame(animate);
 }
 reset();resize();animate();
 return {load,update,reset,dispose(){disposed=true;cancelAnimationFrame(raf);observer.disconnect();controls.dispose();clear();
  grid.geometry.dispose();grid.material.dispose();plate.geometry.dispose();plate.material.dispose();marker.geometry.dispose();marker.material.dispose();renderer.dispose();renderer.domElement.remove()}};
}

globalThis.AD4LiveRenderer={create:createLiveRenderer};
