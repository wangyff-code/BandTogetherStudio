import type {Hit} from './model'

export type Point = [number,number]
type Window = {prev:Hit,next:Hit,since:number,until:number}
const empty={k:'',s:0,t:0}
const idle:Window={prev:empty,next:empty,since:Infinity,until:Infinity}
export const smooth=(x:number)=>x<=0?0:x>=1?1:x*x*(3-2*x)
const mix=(a:number,b:number,k:number)=>a+(b-a)*k

// Same periodic lanes as MotionScore.Sample. Apply track offsets before wrapping.
export function chart(hits:Hit[],lanes:Record<string,string>,period:number,offset=0){
 const byLane:Record<string,Hit[]>={}
 for(const h of hits){
   const t=h.t+offset
   if(t>=0&&t<period)(byLane[lanes[h.k]]??=[]).push({...h,t})
 }
 function sample(lane:string,time:number):Window{
   const a=byLane[lane]
   if(!a)return idle
   const t=time-Math.floor(time/period)*period
   let lo=0,hi=a.length
   while(lo<hi){
     const m=(lo+hi)>>1
     if(a[m].t<=t)lo=m+1
     else hi=m
   }
   const prev=a[lo-1]||a[a.length-1],next=a[lo]||a[0]
   return {prev,next,since:t-prev.t+(lo===0?period:0),until:next.t-t+(lo===a.length?period:0)}
 }
 return sample
}
export type Chart=ReturnType<typeof chart>

export function gesture(w:Window,key:string,release=.21){
 return Math.max(w.prev.k===key?w.prev.s*smooth(1-w.since/release):0,
                 w.next.k===key?w.next.s*smooth(1-w.until/.15):0)
}

// Same cyclic stroke endpoints as MotionScore.Bow in the game.
export function bow(w:Window){
 const end=(h:Hit)=>h.k==='bowDown'?h.s:h.k==='bowUp'?-h.s:0
 const span=w.since+w.until
 if(span>0&&span<=2.01&&w.prev.k!==w.next.k)
   return mix(end(w.prev),end(w.next),smooth(w.since/span))
 return gesture(w,'bowDown',.44)-gesture(w,'bowUp',.44)
}

// Drums.cs uses texture pixels from kit centre, Y down. Only the hand
// controller looks 50 ms ahead. Visible stick tips follow the current clock.
const targets:Record<string,[number,number,number,number]>={
 crash:[-29,-43,-81,-63],hat:[43,-72,96,-111],tom:[19,-48,82,-61],snare:[1,-59,35,-5]
}
export function stroke(c:Chart,lane:string,t:number,amount:number){
 const left=lane==='left'
 const [x,y,u,v]=left?[17,-59,78,-83]:[50,-74,91,-126]
 const w=c(lane,t)
 if(!w.prev.k)return {x,y,u,v,contact:0}
 const gap=w.since+w.until
 const lift=Math.min(w.next.k==='crash'?.285:.205,gap*.55)
 const rebound=Math.min(w.prev.k==='crash'?.24:.174,gap*.45)
 const after=t-w.since< -1e-6?0:1-smooth(w.since/rebound)
 const before=t+w.until< -1e-6?0:1-smooth(w.until/lift)
 const next=before>after,h=next?w.next:w.prev,k=Math.max(before,after)
 const arc=Math.sin(Math.PI*k)*h.s*amount*Math.min(1,gap/.32)*(next?1:.62)
 const [gx,gy,tx,ty]=targets[h.k]||targets.snare
 const handX=mix(x,gx,k)-4*arc,handY=mix(y,gy,k)-23*arc
 let tipX=mix(u,tx,k)-10*arc,tipY=mix(v,ty,k)-62*arc
 if(h.k==='crash'){
   const angle=mix(-.375,-2.76,k),end=smooth((k-.85)/.15)
   tipX=mix(handX+Math.cos(angle)*65,tx,end)
   tipY=mix(handY+Math.sin(angle)*65,ty,end)
 }
 return {x:handX,y:handY,u:tipX,v:tipY,contact:smooth((k-.64)/.36)}
}
export function pulse(w:Window,k:string,t:number,seconds:number){
 return w.prev.k===k&&t-w.since>=-1e-6?w.prev.s*(1-smooth(w.since/seconds)):0
}
export function pedal(c:Chart,t:number){
 const w=c('foot',t)
 return Math.max(pulse(w,'kick',t,.18),w.next.k==='kick'&&t+w.until>=-1e-6?w.next.s*(1-smooth(w.until/.084)):0)
}

// Inputs to the measured limb response. Normalize local grip offsets by
// maximum travel so the same regression tolerance works for all instruments.
function controls(c:Chart,id:string,t:number,beat:number,amount:number){
 const g=(lane:string,k:string,r=.21)=>amount*gesture(c(lane,t),k,r)
 switch(id){
 case 'btsticks':{
   const l=stroke(c,'left',t+.05,amount),r=stroke(c,'right',t+.05,amount)
   const s=t+.035,w=c('left',s)
   const accent=pulse(w,'snare',s,.24)+pulse(w,'crash',s,.3)
   return [(l.x-17)/46,(l.y+59)/23,(r.x-50)/31,(r.y+74)/26,
     amount*pedal(c,s),amount*accent,amount*Math.cos(2*Math.PI*s/beat)]
 }
 case 'btkeys':return [g('right','keyR'),g('left','keyL')]
 case 'btbass':return [g('right','pluck'),g('left','shift')]
 case 'harmonica':return [(12*g('body','blow')-14*g('body','rest'))/14]
 case 'accordion':return [g('body','pull',.46)-g('body','push',.46)]
 case 'btmic':return [(.19*g('head','raise',.46)-.16*g('head','lower',.46)-.12*g('head','nod'))/.19]
 default:return [g('right','down')-g('right','up')+.5*g('right','pluck')]
 }
}

// Sample history directly, so scrubbing and playback have identical lag.
export function responseInputs(c:Chart,id:string,t:number,beat:number,amount=1){
 const values=[1]
 for(const frames of [0,3,6,9,12,15,18]){
   values.push(...controls(c,id,t-frames/60,beat,amount))
 }
 return values
}
