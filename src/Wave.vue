<script setup lang="ts">
import {ref,onMounted,onBeforeUnmount,watch} from 'vue'
import {type Track,type Hit} from './model'
const props=defineProps<{tr:Track,len:number,tint:string,score:Hit[],zoom:number,offset:number}>()
const el=ref<HTMLCanvasElement>()
function draw(){
 const c=el.value
 if(!c)return
 const d=Math.min(2,devicePixelRatio)
 const w=c.width=Math.min(16000,Math.round(c.clientWidth*d)),h=c.height=Math.round(c.clientHeight*d)
 const ctx=c.getContext('2d')!,{tr,len,tint}=props
 if(!len)return
 const step=len/w*200,offset=props.offset*200,arr=tr.meta.wave
 ctx.fillStyle=tint+'13';ctx.fillRect(props.offset/len*w,0,tr.meta.seconds/len*w,h)
 ctx.fillStyle=tint+'88';ctx.fillRect(0,h/2,w,1)
 for(const [start,end] of tr.meta.active)ctx.fillRect((start+props.offset)/len*w,h-2*d,(end-start)/len*w,2*d)
 const gain=Math.pow(10,tr.db/20)/Math.max(.12,tr.meta.peak)
 for(let x=0;x<w;x++){
   const start=x*step-offset,end=start+step
   let a=0
   for(let i=Math.max(0,Math.floor(start));i<Math.min(arr.length,end);i++)a=Math.max(a,arr[i])
   const height=Math.min(1,a/255*gain)*h*.87
   ctx.fillStyle=tint
   if(height>.2)ctx.fillRect(x,(h-height)/2,1,height)
 }
 ctx.fillStyle='#dcecff9c'
 for(const hit of props.score)ctx.fillRect((hit.t+props.offset)/len*w,0,1,4*d)
}
const resize=new ResizeObserver(draw)
onMounted(()=>{resize.observe(el.value!);draw()})
watch(()=>[props.tr.meta,props.tr.db,props.offset,props.tint,props.len,props.score,props.zoom],draw)
onBeforeUnmount(()=>resize.disconnect())
</script>
<template><canvas class="wave" ref="el"></canvas></template>
