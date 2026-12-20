<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref,watch} from 'vue'
import {Application,Texture,Sprite} from 'pixi.js'
import {type Song,type Hit,audible,color,duration} from './model'
import {chart} from './motion'
import {performer} from './performer'
const props=defineProps<{song:Song,time:number,focus:number,assets:string[],lanes:Record<string,string>,scores:Hit[][],selected:number}>()
const blank=chart([],{},1)
const timeline=computed(()=>{
 const period=duration(props.song)
 const bpm=Math.max(20,Math.min(400,props.song.bpm||120))
 const raw=period*bpm/60
 const rounded=raw%1===.5?2*Math.round(raw/2):Math.round(raw)
 const beats=Math.max(Math.ceil(period/3),Math.min(Math.floor(period*400/60),rounded))
 return {beat:period&&beats?period/beats:.5,
   parts:props.scores.map((hits,i)=>chart(hits,props.lanes,period,props.song.tracks[i]?.offset))}
})
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
const host=ref<HTMLDivElement>()
const screen=document.createElement('canvas'),background=document.createElement('canvas')
const W=1280,H=408
for(const c of [screen,background]){c.width=W;c.height=H}
let p=background.getContext('2d')!
let app:Application|undefined,tex:Texture|undefined,dead=false
const images:Record<string,HTMLImageElement>={}
const tau=Math.PI*2
function line(x:number,y:number,X:number,Y:number,w:number,c:string){
 p.beginPath();p.moveTo(x,y);p.lineTo(X,Y);p.strokeStyle=c;p.lineWidth=w;p.stroke()
}
function rect(x:number,y:number,w:number,h:number,c:string|CanvasGradient,r=0){
 p.fillStyle=c;p.beginPath();p.roundRect(x,y,w,h,r);p.fill()
}
function dot(x:number,y:number,r:number,c:string,sy=1){
 p.fillStyle=c;p.beginPath();p.ellipse(x,y,r,r*sy,0,0,tau);p.fill()
}
function glow(x:number,y:number,r:number,c:string){
 const g=p.createRadialGradient(x,y,0,x,y,r);g.addColorStop(0,c);g.addColorStop(1,'transparent')
 rect(x-r,y-r,r*2,r*2,g)
}
function cabin(){
 p=background.getContext('2d')!
 p.lineCap='round'
 const g=p.createLinearGradient(0,0,0,H);g.addColorStop(0,'#081221');g.addColorStop(.65,'#233951');g.addColorStop(1,'#08121e')
 rect(0,0,W,H,g)
 for(let x=-180;x<W;x+=202){
  rect(x,0,199,337,'#132639',12);rect(x+6,15,187,307,'#203348',11)
  for(let y=36;y<330;y+=54)for(const dx of [13,180])dot(x+dx,y,3,'#0e1b2b')
  for(let y=243;y<310;y+=10)rect(x+52,y,96,6,'#101e2b',2)
 }
 for(let x=140;x<W;x+=250){
   dot(x,147,103,'#101a28');dot(x,147,97,'#455970');dot(x,148,94,'#263c50')
   for(let a=0;a<tau;a+=tau/12)dot(x+87*Math.cos(a),148+87*Math.sin(a),3,'#0c1927')
   dot(x,148,80,'#0a1624');p.save()
   p.beginPath();p.arc(x,148,73,0,tau);p.clip()
   const water=p.createLinearGradient(0,70,0,223)
   water.addColorStop(0,'#26859f');water.addColorStop(.47,'#11546c');water.addColorStop(1,'#061a30')
   rect(x-73,74,148,148,water)
   for(let j=0;j<36;j++)dot(x-72+(j*53%143),74+j*17%150,1+j%2,'#93ecec55')
   for(let j=0;j<4;j++){const fx=x-48+(j*31),fy=117+(j*47+x)%58
     dot(fx,fy,7,'#04253d99',.38);line(fx-9,fy-3,fx-9,fy+3,3,'#06263d99')}
   line(x-2,66,x-80,215,14,'#b1ffff0e');line(x+16,68,x-62,218,5,'#b1ffff12')
   p.restore()
   rect(x-50,19,100,17,'#071323',5);rect(x-40,24,80,6,'#cefff6',3);glow(x,35,122,'#81e2e259')
 }
 for(let y=0;y<3;y++){rect(0,307+y*12,W,10,'#09141f');rect(0,309+y*12,W,3,'#465568')}
 for(const x of [0,1248,498,759]){
  rect(x,0,31,347,'#0e1723');rect(x+6,0,19,342,'#364454');rect(x+7,0,3,342,'#596579')
  for(let y=9;y<320;y+=96)rect(x-3,y,37,16,'#172939',4)
 }
 for(const y of [0,12]){
  p.beginPath();p.moveTo(0,y);p.bezierCurveTo(120,70+y,218,0,360,-12);p.strokeStyle='#060f17';p.lineWidth=6;p.stroke()
 }
 rect(0,345,W,65,'#0c1723')
 for(let x=-130;x<W;x+=90)line(x,350,x+(x-640)*.26,408,2,'#243548')
 for(const y of [346,349,360,377,404])rect(0,y,W,2,'#324354')
 for(let x=40;x<W;x+=240){rect(x,346,31,3,'#ffc885');glow(x+15,345,48,'#ffba6b55')}
 const shade=p.createLinearGradient(0,0,W,0)
 shade.addColorStop(0,'#050c18c4');shade.addColorStop(.18,'transparent');shade.addColorStop(.82,'transparent');shade.addColorStop(1,'#050c18c4')
 rect(0,0,W,H,shade)
}
function paint(){
 if(dead)return
 p=screen.getContext('2d')!
 p.lineCap='round';p.drawImage(background,0,0)
 const tracks=props.song.tracks, ids=tracks.length?tracks.map((_,i)=>i):[0,1,2,3]
 const shown=props.focus>=0&&tracks[props.focus]?[props.focus]:ids
 const step=Math.min(290,1220/shown.length)
 const adjacentKits=shown.some((i,j)=>j>0&&tracks[i]?.inst==='btsticks'&&tracks[shown[j-1]]?.inst==='btsticks')
 shown.forEach((i,j)=>{
  const tr=tracks[i],scale=shown.length===1?(tr?.inst==='btbass'?1.77:1.89):Math.min(1.56,step/(adjacentKits?205:184))
  const x=640+(j-(shown.length-1)/2)*step
  p.save();p.translate(x,360);p.scale(scale,scale)
  if(tr&&props.selected===i)glow(0,-65,116,color(i)+'40')
  const id=tr?.inst||['btbass','btmic','btsticks','btkeys'][i]
  dot(0,0,id==='btsticks'?92:52,'#020812bb',.10)
  if(tr&&!audible(tr,props.song))p.globalAlpha=.34
  performer(p,images,i,color(i),id,timeline.value.parts[i]||blank,props.time,timeline.value.beat,reduced.matches?.35:1)
  p.restore()
  if(tr){
   p.font='bold 17px Microsoft YaHei, sans-serif';p.textAlign='center';p.fillStyle=audible(tr,props.song)?color(i):'#718297';p.fillText(tr.label,x,389,step-5)
  }
 })
 if(app&&tex){tex.source.update();app.render()}
}
onMounted(async()=>{
 cabin()
 host.value!.appendChild(screen)
 for(const name of props.assets.filter(n=>n.endsWith('.png'))){
   const img=new Image();img.onload=()=>{images[name]=img;paint()};img.src=name
 }
 paint()
 try{
  const gpu=new Application()
  await gpu.init({width:W,height:H,autoStart:false,preference:'webgl',background:'#0c131c'})
  if(dead){gpu.destroy(true);return}
  tex=Texture.from(screen);gpu.stage.addChild(new Sprite(tex))
  app=gpu;host.value!.replaceChildren(gpu.canvas);paint()
 }catch{ /* Canvas remains available on systems without WebGL. */ }
})
watch(()=>[props.time,props.focus,timeline.value,props.selected,props.song.tracks.map(t=>[t.inst,t.label,t.mute,t.solo])],paint)
onBeforeUnmount(()=>{dead=true;app?.destroy(true,{children:true,texture:true})})
</script>
<template><div class="theatre" ref="host"></div></template>
