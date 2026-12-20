import {markRaw} from 'vue'
import {type Track,type Hit,type Info,type Layer,resolve,uid} from './model'

export const sample=(t:number)=>Math.round(t*24000)/24000

// Audio buffers, waveform metadata and automatic scores are replaced, never mutated.
export function copyTrack(t:Track):Track{
  const {meta,auto,...rest}=t
  return {...JSON.parse(JSON.stringify(rest)),meta,auto}
}

// Flatten each input into clips referencing its original files. No intermediate OGG.
function compose(target:Track,inputs:Track[],start:number,end:number,merge:boolean){
  const layers:Layer[]=[]
  target.files=[];target.names=[]
  target.offset=start
  for(const t of inputs){
    const {fadeIn=0,fadeOut=0}=t.edit||{}
    const length=t.meta.seconds
    t.files.forEach((file,i)=>{
      const l:Layer=t.edit?.layers?.[i]??{begin:0,at:0,seconds:length,db:0,fades:[]}
      const at=t.offset+l.at
      const left=Math.max(start,at),right=Math.min(end,at+l.seconds)
      const seconds=sample(right-left)
      if(seconds<=0)return
      const origin=l.begin-l.at
      const fades=l.fades.slice()
      if(fadeIn)fades.push([origin,origin+fadeIn])
      if(fadeOut)fades.push([origin+length,origin+length-fadeOut])
      const db=l.db+(merge?t.db-(t.baseMaster??0):0)
      layers.push({begin:sample(origin+left-t.offset),at:sample(left-start),seconds,db,fades})
      target.files.push(file);target.names.push(t.names[i])
    })
  }
  if(!layers.length)throw Error('所选区间没有音源片段')
  if(layers.length>32)throw Error('合并后超过单声部 32 个音源片段的上限')
  target.edit={layers,span:sample(end-start)}
}

export function sliceTrack(t:Track,start:number,end:number,newId=false){
  const out=copyTrack(t)
  if(newId){
    out.id=uid();out.label+=' · 后段'
    delete out.md5;delete out.encoded
  }
  compose(out,[t],start,end,false)
  const a=sample(start-t.offset),b=sample(end-t.offset)
  const trim=(hits:Hit[])=>hits.filter(h=>h.t>=a&&h.t<b).map(h=>({...h,t:h.t-a}))
  out.auto=markRaw(trim(t.auto));out.manual=trim(t.manual);out.custom=trim(t.custom)
  out.exclude=t.exclude.filter(([x,y])=>x<b&&y>=a)
    .map(([x,y,k])=>[Math.max(x,a)-a,Math.min(y,b)-a,k])
  return out
}

export function combine(inputs:Track[],lanes:Info['lane']){
  const out=copyTrack(inputs[0])
  const start=Math.max(0,Math.min(...inputs.map(t=>t.offset)))
  const end=Math.max(...inputs.map(t=>t.offset+t.meta.seconds))
  compose(out,inputs,start,end,true)
  out.db=0;out.baseMaster=0
  // Preserve the audible score of matching instruments. Primary wins exact ties.
  const same=inputs.filter(t=>t.inst===out.inst)
  const join=(get:(t:Track)=>Hit[])=>{
    const seen=new Set<string>(),hits:Hit[]=[]
    for(const t of same)for(const h of get(t)){
      const time=h.t+t.offset-start,key=lanes[h.k]+'@'+time.toFixed(8)
      if(time<0||time>=end-start||seen.has(key))continue
      seen.add(key);hits.push({...h,t:time})
    }
    return hits.sort((a,b)=>a.t-b.t)
  }
  out.auto=markRaw(join(t=>t.auto))
  out.mode=same.some(t=>t.mode!=='auto')?'custom':'auto'
  out.custom=out.mode==='custom'?join(t=>resolve(t,lanes,end)):[]
  out.manual=[];out.exclude=[];out.legacy=false
  return out
}
