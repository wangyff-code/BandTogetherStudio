export type Hit={t:number,k:string,s:number}
export type Meta={url:string,seconds:number,wave:number[],peak:number,active:number[][],tempo:number}
export type Layer={begin:number,at:number,seconds:number,db:number,fades:[number,number][]}
export type Edit={layers?:(Layer|null)[],span?:number,fadeIn?:number,fadeOut?:number}
export type Track={
  id:string,label:string,inst:string,files:string[],names:string[],db:number,offset:number,
  mode:'auto'|'assist'|'custom',auto:Hit[],manual:Hit[],custom:Hit[],exclude:[number,number,string?][],
  mute:boolean,solo:boolean,sensitivity:number,meta:Meta
  legacy?:boolean,scan?:boolean,md5?:string,encoded?:boolean
  baseMaster?:number,edit?:Edit
}
export type Song={id:string,title:string,bpm:number,range:number,source:string,tracks:Track[],master:number}
export type Project={title:string,id:string,version:string,quality:string,songs:Song[]}
export type Info={actions:Record<string,Record<string,string>>,lane:Record<string,string>,names:Record<string,string>,demo:boolean,assets:string[]}
export const api=()=> (window as any).pywebview.api
export const uid=()=>crypto.randomUUID().slice(0,12)
export const colors=['#44dcb5','#f5bb68','#bb9aff','#67bafa','#f68892','#91d676','#e7a1dd']
export const color=(i:number)=>colors[i%colors.length]
export const freshSong=():Song=>({title:'未命名歌曲',id:uid(),bpm:120,source:'',range:600,tracks:[],master:0})
export const fresh=():Project=>({title:'我的乐队',id:'band-'+uid().slice(0,6),version:'1.0.0',quality:'normal',songs:[freshSong()]})
export const duration=(s:Song)=>Math.max(0,...s.tracks.map(t=>t.meta.seconds+t.offset))
export const audible=(t:Track,s:Song)=>!t.mute&&(!s.tracks.some(t=>t.solo)||t.solo)
export function resolve(track:Track,lanes:Info['lane'],length:number){
  const {mode,auto,manual,custom,offset,exclude}=track
  const all=mode==='custom'?custom:mode==='auto'?auto:[
    ...auto.filter(h=>!exclude.some(([a,b,lane])=>(!lane||lanes[h.k]===lane)&&a<=h.t&&h.t<=b)
      &&!manual.some(m=>lanes[h.k]===lanes[m.k]&&Math.abs(h.t-m.t)<.065)),...manual]
  return all.filter(h=>h.t+offset>=0&&h.t+offset<length).slice().sort((a,b)=>a.t-b.t)
}
export const clock=(t:number,ms=false)=>{
 const n=Math.round(Math.max(0,t)*1000)
 return String(Math.floor(n/60000)).padStart(2,'0')+':'+String(Math.floor(n/1000)%60).padStart(2,'0')+(ms?'.'+String(n%1000).padStart(3,'0'):'')
}
export function data(project:Project,lanes:Info['lane']){
 return {...project,songs:project.songs.map(song=>{
   const length=duration(song)
   return {...song,length,tracks:song.tracks.map(t=>{
     const {meta,...rest}=t
     return {...rest,tempo:meta.tempo,resolved:resolve(t,lanes,length).map(h=>({...h,t:h.t+t.offset}))}
   })}
 })}
}
