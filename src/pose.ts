import rig from './rig.json'
import {bow,gesture,responseInputs,type Chart,type Point} from './motion'
type Transform=[number,number,number]

// World pixels, screen axes. Standing poses are relative to the torso,
// seated poses to the fixed drum kit. See tests/poses.py for joint order.
export function pose(c:Chart,id:string,t:number,beat:number,amount=1){
 if(id==='btviolin'||id==='btsax')return duetPose(c,id,t,amount)
 const model=rig[id as keyof typeof rig]??rig.guitar
 const input=responseInputs(c,id,t,beat,amount)
 const data=model.response.map(row=>{
   let value=row[0]
   for(let i=1;i<row.length;i++)value+=row[i]*input[i]
   return value
 })
 function point(i:number):Point{return [data[i],data[i+1]]}
 function transform(i:number):Transform{return [data[i],data[i+1],data[i+2]]}
 return {right:point(0),left:point(2),rightElbow:point(4),leftElbow:point(6),
   head:transform(8),torso:transform(11),foot:point(14),item:model.item as Transform}
}

// Coordinates are relative to the torso, in display pixels. The violin tile
// runs horizontally, while the saxophone uses the upright pickup sprite.
function duetPose(c:Chart,id:string,t:number,amount:number){
 const violin=id==='btviolin'
 const item:Transform=violin?[26,-28,-.245]:[31,8,.054]
 const [x,y,a]=item,scale=violin?.38:.43
 const grip=(u:number,v:number):Point=>[x+scale*(u*Math.cos(a)-v*Math.sin(a)),y+scale*(u*Math.sin(a)+v*Math.cos(a))]
 const l=c('left',t),r=c('right',t)
 const lower=amount*gesture(r,'lowerKey'),upper=amount*gesture(l,'upperKey')
 const right=violin?grip(-26,46+30*amount*bow(r)):grip(-15-5*lower,25-7*lower)
 const left=violin?grip(24+8*amount*gesture(l,'shift',.42),-12):grip(-17+4*upper,-27+6*upper)
 // Bend both elbows below the grip. Solve on every seek, without frame history.
 function elbow([hx,hy]:Point):Point{
   const dx=hx+4,dy=hy+22,d=Math.max(1,Math.hypot(dx,dy))
   const depth=Math.sqrt(Math.max(0,24*24-d*d/4))
   return [-4+dx/2-dy/d*depth,-22+dy/2+dx/d*depth]
 }
 return {right,left,rightElbow:elbow(right),leftElbow:elbow(left),item,
   head:[2,-40,violin?.105:.04] as Transform,torso:[0,0,.05] as Transform,foot:[-1,111] as Point}
}
