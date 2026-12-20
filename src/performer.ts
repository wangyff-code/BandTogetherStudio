import {pedal,stroke,type Chart,type Point} from './motion'
import {pose} from './pose'

type Sheet=[string,number,number,number,number,number]
const sheets:Record<string,Sheet>={
 btviolin:['duet.png',4,300,216,80,.38],btsax:['duet.png',88,0,120,208,.43],
 guitar:['misc.png',0,0,97,254,.5],btbass:['tour.png',422,0,100,256,.5],
 btkeys:['tour.png',62,0,180,126,.44],btmic:['tour.png',0,0,56,112,.38],
 accordion:['misc.png',164,5,92,110,.5],harmonica:['misc.png',102,16,58,21,.5]
}

export function performer(p:CanvasRenderingContext2D,images:Record<string,HTMLImageElement>,i:number,accent:string,
                          id:string,c:Chart,t:number,beat:number,amount:number){
 const a=pose(c,id,t,beat,amount),kit=id==='btsticks'
 const skin=['#d9a47c','#f6c29a','#b67a57','#efb68e'][i%4]
 const navy='#101c2b',fabric='#344d65',edge='#0c1623'
 function rect(x:number,y:number,w:number,h:number,color:string,r=0){
   p.fillStyle=color;p.beginPath();p.roundRect(x,y,w,h,r);p.fill()
 }
 function dot(x:number,y:number,r:number,color:string){
   p.fillStyle=color;p.beginPath();p.arc(x,y,r,0,Math.PI*2);p.fill()
 }
 function line(x:number,y:number,u:number,v:number,w:number,color:string){
   p.strokeStyle=color;p.lineWidth=w;p.beginPath();p.moveTo(x,y);p.lineTo(u,v);p.stroke()
 }
 function at(x:number,y:number,r:number,fn:()=>void){
   p.save();p.translate(x,y);p.rotate(r);fn();p.restore()
 }
 function polygon(color:string,...pts:Point[]){
   p.fillStyle=color;p.beginPath()
   for(const xy of pts)p.lineTo(...xy)
   p.closePath();p.fill()
 }
 p.save()
 p.translate(kit?0:id==='accordion'?-24:id==='harmonica'||id==='btmic'?-10:-17,kit?-70:-118)
 const [tx,ty,r]=a.torso
 const hip:Point=kit?[-14,-7]:[-1.6,28]
 const shoulder:Point=[tx-5+22*Math.sin(r),ty-22*Math.cos(r)]
 function leg(front:boolean){
   const [x,y]:Point=kit?(front?[23,5]:[22,3]):(front?[1,68]:[3,68])
   const [fx,fy]:Point=front?a.foot:kit?[11,44]:[2,111]
   const col=front?'#263c51':navy
   line(...hip,x,y,19,edge);line(x,y,fx-5,fy-4,14,edge)
   line(...hip,x,y,17,col);line(x,y,fx-5,fy-5,12,col)
   if(front){
     line(hip[0]+3,hip[1],x+3,y-2,3,'#3e5467')
     rect(x-5,y-6,12,12,'#19293b',4)
     line(x-1,y-2,x+5,y-2,1,'#5b7283')
   }
   at(fx,fy,kit&&front?-.4:0,()=>{
     rect(-11,-12,12,18,edge,2);rect(-11,-3,25,9,'#0b131f',3)
     rect(-11,4,25,2,'#435363',1);rect(-10,-11,10,2,'#536a7a',1)
     rect(1,0,10,1,'#435363')
   })
 }
 function arm(front:boolean){
   const [ex,ey]=front?a.rightElbow:a.leftElbow
   const [hx,hy]=front?a.right:a.left
   const [x,y]=shoulder
   line(x,y,ex,ey,13,edge);line(ex,ey,hx,hy,10,edge)
   line(x,y,ex,ey,11,front?'#465e74':fabric)
   line(x,y,x*.6+ex*.4,y*.6+ey*.4,11.6,front?accent:'#30465c')
   line(ex,ey,hx,hy,8,front?skin:'#b47c61')
   line(ex,ey,.78*ex+.22*hx,.78*ey+.22*hy,10.5,navy)
   dot(hx,hy,5.3,navy);dot(hx+1,hy-1,4,front?skin:'#b47c61')
   if(front){
     dot(x,y,3.7,navy);dot(x,y,2.4,accent)
     line(hx-1,hy-1,hx+3,hy,1.2,'#8e5746')
   }
 }
 function head(){
   const [x,y,angle]=a.head
   line(tx-4,ty-25,x-3,y+5,11,skin)
   at(x,y,angle,()=>{
     rect(-12,-13,22,24,'#352835',8)
     rect(-6,-11,17,23,skin,5)
     polygon(skin,[9,-3],[14,4],[9,4])
     if(i%3===0){
       rect(-6,6,17,8,'#53382d',4)
       rect(-6,0,4,11,'#53382d',2)
     }
     line(8,7,11,7,1.3,'#723e32')
     dot(8,0,1.35,'#152232');line(6,-3,10,-2,1.2,'#593727')
     rect(-13,-17,24,11,accent,5)
     rect(-14,-10,i%2?30:26,4,navy,1.5)
     line(-8,-9,-8,-1,3,edge);dot(-8,1,5,edge);dot(-8,1,3,'#58697a')
     rect(4,-15,3,4,'#fbefc7',1)
   })
 }
 function body(){
   leg(false);leg(true)
   line(tx,ty,...hip,26,navy)
   at(tx,ty,r,()=>{
     rect(-15,-28,29,56,navy,10)
     polygon(fabric,[-14,-23],[-1,-29],[11,-22],[16,-7],[12,18],[-12,18])
     rect(-12,-29,22,5,accent,2)
     line(5,-22,9,14,3,'#162637')
     rect(-14,16,28,6,'#091320',2);rect(6,17,6,4,'#94a4ad',1)
     rect(-12,5,12,13,'#1d3144',2);rect(-12,5,12,2,'#567084')
   })
   head()
 }
 function instrument(){
   const [asset,sx,sy,w,h,scale]=sheets[id]??sheets.guitar
   at(...a.item,()=>{
     p.scale(scale,scale)
     if(id==='btviolin')p.scale(.9,1)
     if(images[asset]){p.drawImage(images[asset],sx,sy,w,h,-w/2,-h/2,w,h);return}
     if(id==='btviolin'||id==='btsax')return
     // Keep the same sprite bounds when running outside the game tree.
     if(id==='btmic'){line(0,-19,0,50,12,'#8e9ca4');dot(0,-25,26,'#c4d4d9')}
     else if(id==='btkeys'){
       line(-81,-52,70,21,8,'#846042')
       rect(-90,0,180,57,edge,5)
       for(let j=-84;j<84;j+=12)rect(j,14,10,34,'#cccfcf')
     }else if(id==='accordion'){
       rect(-46,-55,92,110,'#833c38',6)
       for(let j=-16;j<46;j+=6)rect(j,-52,4,104,edge)
       for(let j=-50;j<50;j+=10)rect(-43,j,22,8,'#e6e5cb')
     }else if(id==='harmonica'){
       rect(-29,-10,58,20,'#8da3b1',4);rect(-28,-3,56,7,navy)
     }else{
       const wood=id==='btbass'?'#985338':'#bd874f'
       dot(0,80,46,wood);dot(0,34,37,wood);dot(0,47,16,edge)
       rect(-8,-126,16,152,'#6f4933',3)
       for(let j=-5;j<=5;j+=5)line(j,-120,j,90,1,'#e8d5b6')
     }
   })
 }
 function drums(){
   const tex=images['tour.png']
   p.save();p.scale(.5,.5)
   if(tex){
     p.drawImage(tex,0,484,400,280,-200,-140,400,280)
     for(const left of [true,false]){
       const w=c(left?'left':'right',t),dt=w.since
       const strength=t-dt>=-1e-6?w.prev.s:0
       const swing=w.prev.k===(left?'crash':'hat')&&dt<.65?
         Math.sin(dt*49)*Math.exp(-dt*(left?6:12))*strength*(amount<1?.03:.16):0
       at(left?-132:133,left?-56:-103,swing,()=>p.drawImage(tex,412,left?484:524,132,36,-66,-21,132,36))
       if(w.prev.k===(left?'snare':'tom')&&dt<.12){
         const x=left?209:286,y=left?277:221,width=left?64:68
         const drop=Math.sin(dt*112)*Math.exp(-dt*25)*strength*(amount<1?1:3)
         p.drawImage(tex,x-width/2,484+y-136-5,width,9,x-200-width/2,y-276+drop-5,width,9)
       }
     }
     const kick=pedal(c,t)
     at(-8,131,-.30+.27*kick,()=>p.drawImage(tex,439,589,56,14,-4,-7,56,14))
     at(30,125,-1.98+.46*kick,()=>p.drawImage(tex,439,612,52,16,-4,-8,52,16))
   }else{
     for(const [x,y] of [[-132,-56],[133,-103]]){
       line(x,y,x,132,5,'#afb4b8');rect(x-66,y-8,132,10,'#e9bd68',5)
     }
     for(const [x,y] of [[9,1],[86,-55]]){
       rect(x-36,y,72,48,'#99654a',6);rect(x-36,y-5,72,9,'#c5c3b3',4)
     }
     dot(95,60,79,'#617385');dot(95,60,71,navy)
   }
   p.restore()
 }
 function stick(hand:Point,lane:string){
   const plan=stroke(c,lane,t,amount)
   const dx=plan.u/2-hand[0],dy=plan.v/2-hand[1]
   const length=Math.max(22,Math.min(44,33+(Math.hypot(dx,dy)-33)*plan.contact))
   at(...hand,Math.atan2(dy,dx)+Math.PI/2,()=>{
     const tex=images['tour.png']
     if(tex)p.drawImage(tex,412,580,16,106,-4,-72*length/66,8,106*length/66)
     else line(0,12,0,-length,2.5,'#ebc288')
   })
 }
 p.lineCap='round'
 arm(false)
 if(id==='btviolin')instrument()
 body()
 if(kit){
   arm(true);drums()
   stick(a.left,'left');stick(a.right,'right')
 }else{
   if(id==='btviolin'){
     // Bow hair passes through the string contact point, pivoted at the frog.
     const tile=images['duet.png']
     if(tile)at(...a.right,a.item[2]-Math.PI/2,()=>p.drawImage(tile,0,276,144,18,-17*.38,-12*.38,144*.38,18*.38))
   }else{
     instrument()
     if(id==='btsax'){
       // The far palm sits behind the tube. Only the fingertips cross its edge.
       for(let j=-1;j<=1;j++)line(a.left[0]+2,a.left[1]+j*2.1,a.left[0]+6,a.left[1]+j*2.1+.6,1.7,skin)
     }
   }
   arm(true)
 }
 p.restore()
}
