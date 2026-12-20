<script setup lang="ts">
import {ref,shallowRef,computed,watch,markRaw,onMounted,onUnmounted,nextTick} from 'vue'
import {Scissors,Merge,Redo2,Volume2,Crop,CopyPlus} from 'lucide-vue-next'
import {combine,copyTrack,sample,sliceTrack} from './timeline'
import {AudioLines,Plus,FolderOpen,Save,Download,Trash2,Music2,Play,Pause,SkipBack,Repeat2,Scan,ZoomIn,ZoomOut,SlidersHorizontal,ChevronDown,FilePlus2,Upload,ArrowUp,ArrowDown,Undo2,Copy,ClipboardPaste,Magnet,RotateCcw,CheckCircle2,X,Drum,Headphones} from 'lucide-vue-next'
import {version as studioVersion} from '../package.json'
import Stage from './Stage.vue'
import Wave from './Wave.vue'
import {type Track,type Hit,type Info,type Song,type Project,api,fresh,freshSong,clock,duration,color,uid,resolve,data} from './model'
import {Transport} from './player'
const project=ref<Project>(fresh()),info=ref<Info>(),index=ref(0),sel=ref(0),focus=ref(false),panel=ref('track')
const song=computed(()=>project.value.songs[index.value])
const tracks=computed(()=>song.value.tracks),tr=computed(()=>tracks.value[sel.value])
const len=computed(()=>duration(song.value))
const longSongs=computed(()=>project.value.songs.filter(s=>sample(duration(s))>300))
const scores=computed(()=>tracks.value.map(t=>resolve(t,info.value!.lane,len.value)))
const score=computed(()=>scores.value[sel.value]||[])
const player=new Transport()
const pos=ref(0),playing=ref(false),rate=ref(1),loop=ref(false),a=ref(0),b=ref(0),zoom=ref(1)
const end=computed(()=>b.value||len.value)
const busy=ref(''),msg=ref(''),error=ref(false),dirty=ref(false),handle=ref(''),path=ref(''),result=ref<any>()
const pending=ref<any>(),cacheSources=ref(true),notes=ref<string[]>([]),backup=ref('')
const snap=ref(false),manual=ref<Hit>(),target=ref(''),power=ref(.8),clipboard=ref<Hit[]>([])
type Stem={token:string,name:string,label:string,level:number,inst:string,enabled:boolean}
const ai=ref<{token:string,name:string,title:string,folder:string,installed:boolean,remaining:number,items?:Stem[]}>()
type ByteCount={received:number,total:number}
type Download=ByteCount & {route?:string,current:(ByteCount & {index:number,count:number,label:string})|null}
const transfer=shallowRef<Download>()
const mb=(bytes:number)=>bytes>0&&bytes<10000?'<0.01':(bytes/1e6).toFixed(bytes<1e6?2:1)
const fraction=(x:ByteCount)=>x.total>0?Math.max(0,Math.min(100,Math.floor(100*x.received/x.total))):0
const downloadTitle=computed(()=>{
 if(!transfer.value?.current)return busy.value
 if(busy.value.startsWith('已校验'))return '文件校验完成'
 if(busy.value.startsWith('正在下载'))return '正在下载 AI 分轨扩展'
 if(busy.value.startsWith('连接下载源'))return '正在连接下载源'
 if(busy.value.startsWith('重新连接'))return '正在重新连接'
 return '正在校验文件'
})
const separating=ref(false),cancelling=ref(false),percent=ref(-1)
const selectedStems=computed(()=>ai.value?.items?.filter(x=>x.enabled)??[])
const merging=ref(false),others=ref<string[]>([])
const dragging=ref<{index:number,offset:number}>()
const cutAt=computed(()=>gridTime(pos.value))
const canSplit=computed(()=>tr.value&&cutAt.value>Math.max(0,tr.value.offset)+.001&&cutAt.value<tr.value.offset+tr.value.meta.seconds-.001)
const remaining=computed(()=>tracks.value.filter((_,i)=>i!==sel.value))
const scroller=ref<HTMLElement>(),ruler=ref<HTMLElement>(),width=ref(700)
const fileSize=computed(()=>project.value.songs.reduce((n,s)=>n+duration(s)*s.tracks.length*({small:32,normal:48,high:80}[project.value.quality]||48)/8000,0))
const ticks=computed(()=>{
 const min=len.value*80/(width.value*zoom.value)
 const step=[.05,.1,.25,.5,1,2,5,10,15,30,60,120].find(x=>x>=min)||Math.ceil(min/60)*60
 return Array.from({length:Math.ceil(len.value/step)},(_,i)=>step*i)
})
const modes={auto:'自动',assist:'辅助',custom:'自定义'} as const
const actions=computed(()=>tr.value?info.value!.actions[tr.value.inst]:{})
const intervals=computed(()=>tr.value?.exclude||[])
const laneLabels:Record<string,string>={left:'左手',right:'右手',foot:'脚',body:'双手',head:'头部'}
const modeHint=computed(()=>({auto:'根据音频生成动作，切到辅助可逐点修正。',assist:'双击添加，拖动移动，右击删除。手动点优先。',custom:'只播放手工动作。可从当前自动谱开始编辑。'}[tr.value?.mode]))
type Issue={error:string,reason:string,hint:string,report:string}
const issue=ref<Issue>(),copyStatus=ref(''),reportOpen=ref(false),reportText=ref<HTMLTextAreaElement>()
function notice(s:string,bad=false){
 issue.value=undefined;copyStatus.value='';reportOpen.value=false;msg.value=s;error.value=bad
}
function showIssue(problem:Issue){
 notice(problem.error,true);issue.value=problem
}
async function copyReport(){
 if(!issue.value)return
 try{
   await navigator.clipboard.writeText(issue.value.report)
   copyStatus.value='已复制，可粘贴给 AI'
 }catch{
   reportOpen.value=true
   await nextTick()
   reportText.value?.focus();reportText.value?.select()
   try{if(document.execCommand('copy')){copyStatus.value='已复制，可粘贴给 AI';return}}catch{}
   copyStatus.value='已选中，请按 Ctrl+C 复制'
 }
}
function clean(){dirty.value=false;api().dirty(false)}
function change(){if(!dirty.value){dirty.value=true;api().dirty(true)}}
let timer=0
function stop(){player.stop();playing.value=false}
function seek(t:number){
 pos.value=Math.max(0,Math.min(t,len.value))
 if(playing.value)startAudio()
}
function startAudio(){
 const repeat=loop.value&&end.value-a.value>=.05
 if(repeat&&pos.value>=end.value)pos.value=a.value
 player.play(song.value,pos.value,rate.value,repeat?a.value:0,repeat?end.value:0)
}
async function toggle(){
 if(playing.value){stop();return}
 if(!tracks.value.length||busy.value)return
 await player.ctx.resume()
 if(loop.value&&(pos.value<a.value||pos.value>=end.value))pos.value=a.value
 if(pos.value>=len.value)pos.value=0
 startAudio();playing.value=true
}
function tick(){
 if(playing.value){
   const now=player.position()
   if(loop.value&&now>=end.value)seek(a.value)
   else if(now>=len.value){stop();pos.value=len.value}
   else pos.value=now
   const box=scroller.value
   if(box&&ruler.value){
    const x=pos.value/len.value*ruler.value.offsetWidth
    if(x-box.scrollLeft>box.clientWidth-189||x<box.scrollLeft)box.scrollLeft=Math.max(0,x-20)
   }
 }
 timer=requestAnimationFrame(tick)
}
function range(which:'a'|'b'){
 if(which==='a'){a.value=pos.value;if(a.value>=end.value)b.value=0}
 else{b.value=pos.value;if(end.value<=a.value)a.value=0}
 if(end.value-a.value<.05){a.value=b.value=0}
 loop.value=true
}
function resetRange(){a.value=b.value=0;loop.value=false}
function sync(){player.mix(song.value)}
function choose(i:number){
 sel.value=i;panel.value='track';manual.value=undefined;target.value=Object.keys(actions.value)[0]||''
}
function snapshot(){
 return {tracks:tracks.value.map(copyTrack),sel:sel.value,master:song.value.master}
}
type History=ReturnType<typeof snapshot>
const undo=shallowRef<History[]>([]),redo=shallowRef<History[]>([])
function remember(before=snapshot()){
 undo.value=[...undo.value.slice(-29),before];redo.value=[];change()
}
function restore(forward=false){
 const from=forward?redo:undo,to=forward?undo:redo
 const previous=from.value.at(-1)
 if(!previous)return
 task(forward?'恢复编辑':'撤销编辑',async()=>{
  const current=snapshot()
  stop()
  await player.cache({...song.value,tracks:previous.tracks})
  to.value=[...to.value,current];from.value=from.value.slice(0,-1)
  song.value.tracks=previous.tracks;song.value.master=previous.master
  choose(previous.sel);clampTime();change()
  notice(forward?'已重做':'已撤销')
 })
}
function clampTime(){
 if(a.value>=len.value||b.value>len.value)resetRange()
 seek(pos.value)
}
let editingControl:EventTarget|null=null
function beginControl(e:Event){
 if(editingControl!==e.target)remember()
 editingControl=e.target
}
function finishControl(){editingControl=null}
function gain(e:Event,master=false){
 const value=Number((e.target as HTMLInputElement).value)
 beginControl(e)
 if(master)song.value.master=value
 else tr.value.db=value
 sync()
}
function unity(){
 if(song.value.master!==0){remember();song.value.master=0;sync()}
}
function monitor(t:Track,key:'mute'|'solo'){
 remember();t[key]=!t[key];sync()
}
async function task(label:string,fn:()=>Promise<void>,aiStage=''){
 if(busy.value)return
 busy.value=label;notice('')
 try{await fn()}catch(e:any){
   if(aiStage){
     try{showIssue(await api().ai_explain(aiStage,e.message||String(e)))}
     catch{notice('AI 分轨通信失败，请重新打开程序。',true)}
   }else notice(e.message||String(e),true)
 }finally{busy.value=''}
}
async function activate(i:number){
 undo.value=[];redo.value=[]
 stop();index.value=i;choose(0);pos.value=0;zoom.value=1;resetRange()
 if(scroller.value)scroller.value.scrollLeft=0
 await player.cache(song.value)
}
function confirmLoss(){return !dirty.value||confirm('放弃未保存的工程修改？')}
function newProject(){
 if(!confirmLoss())return
 project.value=fresh();handle.value=path.value=backup.value='';notes.value=[];activate(0);clean();notice('')
}
function addSong(){project.value.songs.push(freshSong());activate(project.value.songs.length-1);change()}
function removeSong(){
 if(!confirm('移除当前歌曲？源文件将保留。'))return
 project.value.songs.splice(index.value,1)
 if(!project.value.songs.length)project.value.songs.push(freshSong())
 activate(0);change()
}
function prepared(r:any){
 const {auto,enhanced,...meta}=r
 return markRaw(meta)
}
async function analyse(t:Track,inst=t.inst,files=t.files,enhance=false){
 const edit=t.edit?.layers?{...t.edit,layers:[...t.edit.layers,...files.slice(t.files.length).map(()=>null)]}:t.edit
 const r=await api().prepare(files,inst,t.sensitivity,true,edit??null)
 t.edit=edit
 t.legacy=false
 if(t.inst!==inst){t.manual=[];t.custom=[];t.exclude=[];t.mode='auto';t.label=info.value!.names[inst]}
 t.inst=inst;t.meta=prepared(r);t.auto=markRaw(r.auto);t.files=files
 if(enhance&&r.enhanced?.length){t.custom=r.enhanced;t.mode='custom'}
}
function openAI(){
 task('选择完整歌曲',async()=>{stop();ai.value=await api().ai_select()||undefined},'select')
}
function separate(){
 const request=ai.value
 if(!request)return
 task('准备 AI 分轨',async()=>{
   ai.value=undefined
   separating.value=true;cancelling.value=false;percent.value=-1
   transfer.value=undefined
   let active=true,polling=false
   const poll=window.setInterval(async()=>{
     if(polling)return
     polling=true
     try{
       const progress=await api().ai_progress()
       if(active&&progress){busy.value=progress.text;percent.value=progress.percent;transfer.value=progress.download}
     }catch{}finally{polling=false}
   },250)
   try{
     const items=await api().ai_run(request.token)
     if(items.error&&!cancelling.value)showIssue(items)
     else if(items.length&&!cancelling.value)ai.value={...request,items}
     else notice('已取消 AI 分轨')
   }finally{active=false;clearInterval(poll);separating.value=false;transfer.value=undefined}
 },'run')
}
function cancelAI(){
 cancelling.value=true;api().ai_cancel()
}
function add(kind='audio',merge=false){
 task('正在读取音频',async()=>{
  stop()
  const separated=kind==='ai'?ai.value:undefined
  const items=separated?selectedStems.value:await api().pick(kind)
  if(separated)ai.value=undefined
  if(!items.length)return
  if(merge){
    const t=copyTrack(tr.value)
    await analyse(t,t.inst,[...t.files,...items.map((i:any)=>i.token)])
    t.names.push(...items.map((i:any)=>i.name));remember();tracks.value[sel.value]=t;choose(sel.value)
  }else{
    const demo=kind==='demo'||kind==='duet'
    const list:Track[]=[]
    if(!demo&&tracks.value.length+items.length>16)throw Error('每首歌最多支持 16 个声部')
    for(const item of items){
      busy.value='分析分轨 · '+item.name
      const t={id:uid(),label:info.value!.names[item.inst],files:[item.token],names:[item.name],inst:item.inst,db:0,offset:0,mode:'auto',mute:false,solo:false,sensitivity:50,manual:[],custom:[],exclude:[]} as unknown as Track
      if(separated)t.label=item.label
      await analyse(t,t.inst,t.files,!!separated)
      list.push(t)
    }
    if(demo&&tracks.value.length)addSong()
    const first=tracks.value.length
    if(demo){
      song.value.title=kind==='duet'?'Harbour Lights':'Night Watch'
      song.value.bpm=kind==='duet'?90:96
      song.value.source='Band Together · '+song.value.title
    }
    else if(!first){
      const candidate=list.find(t=>t.inst==='btsticks'&&t.meta.tempo)||list.find(t=>t.meta.tempo)
      if(candidate)song.value.bpm=candidate.meta.tempo
      if(song.value.title==='未命名歌曲')song.value.title=separated?.title||items[0].name.replace(/\.[^.]*$/,'')
    }
    remember();tracks.value.push(...list);choose(first)
  }
  await player.cache(song.value)
  notice('已载入 '+items.length+' 条音频　·　拖动波形移轨　·　Ctrl + 滚轮缩放　·　S 切开　·　空格播放')
 },kind==='ai'?'import':'')
}
function rescan(inst?:string){
 const t=tr.value
 if(inst&&inst!==t.inst&&(t.custom.length||t.manual.length||t.exclude.length)&&!confirm('更换乐器会清除本轨手工动作，继续？'))return
 task('重新分析中',async()=>{
  stop();const next=copyTrack(t);await analyse(next,inst)
  remember();tracks.value[sel.value]=next;choose(sel.value);await player.cache(song.value);notice('已重新分析')
 })
}
function removeTrack(){
 if(!tr.value||!confirm('删除「'+tr.value.label+'」？保留源文件，可用 Ctrl+Z 撤销。'))return
 stop();remember();tracks.value.splice(sel.value,1);choose(Math.max(0,Math.min(sel.value,tracks.value.length-1)))
 clampTime();player.cache(song.value);notice('已删除音轨 · Ctrl+Z 撤销')
}
function move(direction:number){
 const next=sel.value+direction
 if(next<0||next>=tracks.value.length)return
 remember()
 const [t]=tracks.value.splice(sel.value,1);tracks.value.splice(next,0,t);choose(next);change()
}
function gridTime(time:number){
 const beat=15/(song.value.bpm||120)
 return sample(snap.value?Math.round(time/beat)*beat:time)
}
function editAudio(label:string,make:()=>Track[],remove:string[]=[],focus=0){
 task(label,async()=>{
  stop()
  const created=make()
  const list=tracks.value.slice()
  list.splice(sel.value,1,...created)
  const next=list.filter(t=>!remove.includes(t.id))
  if(next.length>16)throw Error('每首歌最多 16 个声部，可以先合并音轨或用 A–B 裁剪')
  for(const t of created){
   const meta=await api().prepare(t.files,t.inst,t.sensitivity,false,t.edit??null)
   t.meta=prepared({...meta,tempo:t.meta.tempo})
  }
  await player.cache({...song.value,tracks:next})
  remember();song.value.tracks=next;choose(next.indexOf(created[focus]));clampTime()
  notice('已'+label+' · Ctrl+Z 撤销')
  await nextTick()
  scroller.value?.querySelector('.track.chosen')?.scrollIntoView({block:'nearest',inline:'nearest'})
 })
}
function split(){
 if(!canSplit.value)return notice('请把播放头放在选中音轨内部，或关闭吸附后再切开')
 const t=tr.value,at=cutAt.value
 editAudio('切开音轨',()=>[sliceTrack(t,t.offset,at),sliceTrack(t,at,t.offset+t.meta.seconds,true)],[],1)
}
function trim(){
 const t=tr.value,start=Math.max(t.offset,a.value),finish=Math.min(end.value,t.offset+t.meta.seconds)
 if(finish-start<.001)return notice('A–B 区间没有覆盖选中音轨')
 editAudio('保留 A–B 区间',()=>[sliceTrack(t,start,finish)])
}
function duplicate(){
 if(!tr.value)return
 if(tracks.value.length>=16)return notice('每首歌最多 16 个声部')
 stop();remember()
 const t=copyTrack(tr.value)
 t.id=uid();t.label+=' · 副本';delete t.md5;delete t.encoded
 tracks.value.splice(sel.value+1,0,t);choose(sel.value+1)
 notice('已在原位复制音轨，拖动副本可调整位置')
}
function fade(e:Event,key:'fadeIn'|'fadeOut'){
 const input=e.target as HTMLInputElement,t=copyTrack(tr.value)
 const value=Math.min(t.meta.seconds,Math.max(0,Number(input.value)/1000))
 input.value=String(Math.round((t.edit?.[key]||0)*1000))
 if(value===(t.edit?.[key]??0))return
 t.edit={...t.edit,[key]:value}
 editAudio(key==='fadeIn'?'调整淡入':'调整淡出',()=>[t])
}
function showMerge(){
 if(tracks.value.length<2)return
 others.value=remaining.value.length===1?[remaining.value[0].id]:[]
 merging.value=true
}
function mergeTracks(){
 const inputs=[tr.value,...remaining.value.filter(t=>others.value.includes(t.id))]
 merging.value=false
 editAudio('合并音轨',()=>[combine(inputs,info.value!.lane)],others.value)
}
function open(kind='file'){
 if(!confirmLoss())return
 task('读取 Mod 和分轨',async()=>{
  stop()
  const r=await api().load(kind)
  if(!r)return
  for(const s of r.project.songs)s.master??=0
  for(const s of r.project.songs)for(const t of s.tracks){
    busy.value='正在恢复 · '+t.label
    const meta=await api().prepare(t.files,t.inst,t.sensitivity,!!t.scan,t.edit??null)
    if(t.scan){t.auto=meta.auto;t.tempo=meta.tempo;delete t.scan}
    t.meta=prepared({...meta,tempo:t.tempo});t.auto=markRaw(t.auto)
  }
  project.value=r.project;handle.value=r.handle;path.value=r.path;backup.value=''
  await activate(0);clean();notes.value=r.notes||[]
  notice(handle.value?'已打开 '+path.value:'已导入旧工程，保存时新建 Mod')
 })
}
type SaveAction='save'|'copy'|'publish'
function save(as=false){write(as?'copy':'save')}
function write(action:SaveAction){
 task(handle.value&&action==='save'?'检查分轨是否变化':'选择新 Mod 的上级目录',async()=>{
  stop()
  for(const s of project.value.songs){
    if(!s.tracks.length)throw Error(s.title+' 尚未添加音轨')
  }
  const plan=await api().plan(data(project.value,info.value!.lane),handle.value,action,cacheSources.value)
  if(!plan)return
  if(plan.warnings.length){pending.value={...plan,action};return}
  await finish(plan.token,action,false)
 })
}
async function finish(token:string,action:SaveAction,confirmed:boolean){
 busy.value='正在保存并校验 Mod'
 const r=await api().commit(token,confirmed)
 const summary='原样保留 '+r.reused+' 轨，编码 '+r.encoded+' 轨'
 if(action==='publish'){result.value={...r,summary};return}
 const first=!handle.value||action==='copy'
 handle.value=r.handle;path.value=r.path;backup.value=r.backup
 for(const s of project.value.songs)for(const t of s.tracks)Object.assign(t,r.versions[t.id])
 clean()
 notice('已保存 · '+summary+(r.backup?' · 备份位置见曲包设置':'')+' · '+r.folder)
 if(first||r.report.length)result.value={...r,summary,saved:true}
}
function confirmWrite(){
 const p=pending.value
 pending.value=null
 task('正在写入',()=>finish(p.token,p.action,true))
}
function cancelWrite(){
 api().cancel(pending.value.token);pending.value=null
 notice('已取消，Mod 未修改')
}
function stamp(){remember();tr.value.legacy=false}
function setMode(m:Track['mode']){stamp();tr.value.mode=m;manual.value=undefined}
function toCustom(){
 if(tr.value.custom.length&&!confirm('用自动谱替换此轨现有自定义动作？'))return
 stamp();tr.value.custom=tr.value.auto.map(h=>({...h}));tr.value.mode='custom';manual.value=undefined
}
function removeHit(h:Hit){
 const t=tr.value
 if(t.mode==='auto')return
 const arr=t.mode==='custom'?t.custom:t.manual
 const i=arr.findIndex(v=>v.k===h.k&&Math.abs(v.t-h.t)<.00001)
 if(i>=0)arr.splice(i,1)
 if(t.mode==='assist')t.exclude.push([h.t-.025,h.t+.025,info.value!.lane[h.k]])
 manual.value=undefined
}
function del(h:Hit){
 if(tr.value.mode==='auto')return
 stamp();removeHit(h)
}
function insert(at:number,k=target.value,s=power.value,grid=snap.value){
 const t=tr.value,beat=15/song.value.bpm
 if(t.mode==='auto'||!k)return
 const time=grid?Math.round(at/beat)*beat:at
 const h={t:sample(time-t.offset),k,s}
 if(h.t+t.offset<0||h.t+t.offset>=len.value)return
 const arr=t.mode==='assist'?t.manual:t.custom
 const lane=info.value!.lane
 const i=arr.findIndex(m=>lane[m.k]===lane[k]&&Math.abs(m.t-h.t)<.0001)
 if(i>=0)arr.splice(i,1)
 arr.push(h);manual.value=h
}
function apply(at:number,old?:Hit){
 stamp();if(old)removeHit(old)
 insert(at)
}
function point(e:MouseEvent){
 const el=ruler.value!.getBoundingClientRect()
 return Math.min(len.value,Math.max(0,(e.clientX-el.left)/el.width*len.value))
}
function zoomAt(factor:number,x?:number){
 const box=scroller.value,line=ruler.value
 if(!box||!line||!len.value||dragging.value)return
 const left=box.getBoundingClientRect().left+172
 const playhead=pos.value/len.value*line.offsetWidth-box.scrollLeft
 const visible=box.clientWidth-172
 const anchor=x==null?(playhead>=0&&playhead<=visible?playhead:visible/2):Math.max(0,Math.min(visible,x-left))
 const ratio=(box.scrollLeft+anchor)/line.offsetWidth
 zoom.value=Math.min(64,Math.max(1,zoom.value*factor))
 nextTick(()=>box.scrollLeft=ratio*line.offsetWidth-anchor)
}
function wheel(e:WheelEvent){
 if(!e.ctrlKey)return
 e.preventDefault()
 if(e.deltaY)zoomAt(e.deltaY<0?1.25:.8,e.clientX)
}
function boundedOffset(t:Track,time:number){
 return sample(Math.max(Math.min(0,.001-t.meta.seconds),time))
}
function setOffset(t:Track,value:number){
 const offset=boundedOffset(t,value)
 if(t.offset===offset)return
 remember();t.offset=offset;clampTime()
 notice('偏移 '+Math.round(offset*1000)+' ms · Ctrl+Z 撤销')
}
function inputOffset(e:Event){
 const input=e.target as HTMLInputElement
 setOffset(tr.value,Number(input.value)/1000)
 input.value=String(Math.round(tr.value.offset*1000))
}
function dragTrack(e:PointerEvent,i:number){
 if(e.button!==0||dragging.value)return
 const time=point(e),t=tracks.value[i],box=scroller.value!
 choose(i)
 if(time<t.offset||time>t.offset+t.meta.seconds||e.shiftKey){scrub(e);return}
 const was=playing.value,scale=len.value/ruler.value!.offsetWidth,scroll=box.scrollLeft
 stop()
 const el=e.currentTarget as HTMLElement
 el.setPointerCapture(e.pointerId)
 function move(m:PointerEvent){
  if(m.pointerId!==e.pointerId)return
  if(!dragging.value&&Math.abs(m.clientX-e.clientX)<3)return
  const delta=m.clientX-e.clientX+box.scrollLeft-scroll
  const time=t.offset+delta*scale
  dragging.value={index:i,offset:boundedOffset(t,Math.abs(time)<3*scale?0:gridTime(time))}
 }
 function finish(m?:PointerEvent){
  if(m&&m.pointerId!==e.pointerId)return
  const draft=dragging.value
  dragging.value=undefined
  el.removeEventListener('pointermove',move)
  el.removeEventListener('pointerup',finish)
  el.removeEventListener('lostpointercapture',cancel)
  window.removeEventListener('blur',cancel)
  if(el.hasPointerCapture(e.pointerId))el.releasePointerCapture(e.pointerId)
  if(m){
   if(draft)setOffset(t,draft.offset)
   else seek(gridTime(time))
  }
  if(was)toggle()
 }
 function cancel(){finish()}
 el.addEventListener('pointermove',move)
 el.addEventListener('pointerup',finish)
 el.addEventListener('lostpointercapture',cancel)
 window.addEventListener('blur',cancel)
}
function scrub(e:PointerEvent){
 if(e.button!==0)return
 const was=playing.value;stop()
 const move=(m:PointerEvent)=>seek(point(m))
 move(e);window.addEventListener('pointermove',move)
 window.addEventListener('pointerup',()=>{window.removeEventListener('pointermove',move);if(was)toggle()},{once:true})
}
function dragHit(e:PointerEvent,h:Hit){
 if(e.button!==0)return
 stop();seek(h.t+tr.value.offset);target.value=h.k;power.value=h.s;manual.value=h
 if(tr.value.mode==='auto')return
 function drag(m:PointerEvent){seek(point(m))}
 window.addEventListener('pointermove',drag)
 window.addEventListener('pointerup',m=>{
  window.removeEventListener('pointermove',drag)
  if(Math.abs(m.clientX-e.clientX)>2)apply(Math.min(len.value-.001,point(m)),h)
 },{once:true})
}
function block(){
 stamp()
 tr.value.exclude.push([a.value-tr.value.offset,end.value-tr.value.offset]);manual.value=undefined
}
function copyRange(){
 clipboard.value=score.value.filter(h=>h.t+tr.value.offset>=a.value&&h.t+tr.value.offset<end.value).map(h=>({...h,t:h.t+tr.value.offset-a.value}))
 notice('已复制 '+clipboard.value.length+' 个动作点，移动播放头后粘贴')
}
function paste(){
 if(clipboard.value.some(h=>!(h.k in actions.value)))return notice('动作与当前乐器不匹配',true)
 stamp()
 for(const h of clipboard.value)insert(pos.value+h.t,h.k,h.s,false)
}
function midi(){
 task('导入 MIDI 鼓点',async()=>{
  const r=await api().midi()
  if(!r||tr.value.custom.length&&!confirm('替换此轨已有的自定义动作？'))return
  stamp();tr.value.custom=r;tr.value.mode='custom';manual.value=undefined
 })
}
function adjust(){
 stamp()
 for(const h of score.value.slice()){
   const t=h.t+tr.value.offset
   if(t>=a.value&&t<end.value){removeHit(h);insert(t,h.k,power.value,false)}
 }
 manual.value=undefined
}
function keydown(e:KeyboardEvent){
 if(ai.value){if(e.key==='Escape')ai.value=undefined;return}
 if(merging.value){if(e.key==='Escape')merging.value=false;return}
 if(dragging.value)return
 if(pending.value&&e.key==='Escape'){cancelWrite();return}
 if(busy.value||pending.value||result.value||error.value||notes.value.length)return
 if(e.ctrlKey&&e.code==='KeyO'){e.preventDefault();open();return}
 if(e.ctrlKey&&e.code==='KeyS'){e.preventDefault();save(e.shiftKey);return}
 if((e.target as HTMLElement).matches('input:not([type=range]),textarea,select'))return
 if(e.ctrlKey&&['KeyZ','KeyY'].includes(e.code)){e.preventDefault();restore(e.shiftKey||e.code==='KeyY');return}
 if(e.ctrlKey&&e.code==='KeyD'){e.preventDefault();duplicate();return}
 if(e.code==='Space'){e.preventDefault();toggle()}
 if(!tr.value||e.repeat||e.ctrlKey||e.altKey)return
 if(e.code==='Delete'){if(manual.value)del(manual.value);else removeTrack()}
 if(e.code==='KeyS')split()
 if(e.code==='Home')seek(0)
 if(e.code==='End')seek(len.value)
}
const resize=new ResizeObserver(()=>width.value=Math.max(260,(scroller.value?.clientWidth||850)-172))
onMounted(async()=>{
 info.value=await api().info()
 ;(window as any).dropped=(token:string,mod:boolean)=>{
   if(ai.value||merging.value||busy.value||pending.value||result.value||error.value||notes.value.length)return
   if(mod)open(token);else add(token)
 }
 document.addEventListener('dragover',e=>e.preventDefault())
 document.addEventListener('drop',e=>e.preventDefault())
 window.addEventListener('keydown',keydown);tick();await nextTick()
 if(scroller.value)resize.observe(scroller.value)
})
onUnmounted(()=>{stop();cancelAnimationFrame(timer);resize.disconnect();window.removeEventListener('keydown',keydown)})
watch([rate,loop,a,b],()=>{if(playing.value)seek(pos.value)})
</script>
<template>
<div class="studio" v-if="info" @input="change" @change="change">
 <header>
  <div class="brand"><img src="/BandTogetherStudio.png" width="36" height="36" alt="" draggable="false"><b>Band Together <em>Studio</em></b></div>
  <button @click="newProject"><FilePlus2/>新建</button><button @click="open()" title="选择 BandPack.xml、filelist.xml 或旧 JSON 工程 · Ctrl+O"><FolderOpen/>打开</button>
  <button @click="save()" :title="handle?'直接保存到 '+path:'选择上级目录，新建可游玩的 Mod'"><Save/>保存{{dirty?' *':''}}</button>
  <button @click="save(true)" title="将可编辑副本保存到其他目录 · Ctrl+Shift+S">另存为</button>
  <div class="spacer"></div><span class="dim truncate" :title="path">{{project.title}}</span>
  <button class="primary" @click="write('publish')" title="生成不含 Studio 编辑记录的本地副本，不上传"><Download/>精简发布</button>
 </header>
 <aside class="library">
  <h3>{{handle?'正在编辑 Mod':'新曲包'}} <button class="icon" @click="panel='pack'" title="曲包设置"><SlidersHorizontal/></button></h3>
  <div class="album" @click="panel='pack'"><div class="cover"><AudioLines :size="28"/></div>
   <div class="truncate"><b>{{project.title}}</b><small>v{{project.version}} · {{project.songs.length}} 首</small></div>
  </div>
  <h3>歌曲 <button class="icon" @click="addSong" title="新建歌曲"><Plus/></button></h3>
  <div class="songs"><button v-for="(s,i) in project.songs" :key="s.id" :class="{chosen:i===index}" @click="task('切换歌曲',()=>activate(i))">
   <Music2/><span class="truncate">{{s.title}}</span><small>{{clock(duration(s))}}</small>
  </button></div>
  <button class="addSong" @click="addSong"><Plus/>新建歌曲</button>
  <div class="spacer"></div>
  <button class="demo" @click="open('folder')"><FolderOpen/>打开 Mod 文件夹</button>
  <button v-if="info.demo" class="demo" @click="add('demo')"><Headphones/>载入本地示例</button>
  <button class="demo" @click="panel='pack'"><SlidersHorizontal/>曲包与歌曲设置</button>
  <div v-if="!handle" class="estimate"><span>预估体积</span><b>{{fileSize.toFixed(1)}} MB</b></div>
 </aside>
 <section class="main">
  <div class="stageTop">
    <span class="led"></span><b>演奏预览</b><span class="sub">/</span>
    <input class="inline" v-model="song.title" title="编辑曲名" aria-label="曲名">
    <button @click="focus=!focus" :disabled="!tr" :class="{selected:focus}"><Scan/>{{focus?'单人聚焦':'全乐队'}}</button>
  </div>
  <Stage :song="song" :time="pos" :focus="focus?sel:-1" :assets="info.assets" :lanes="info.lane" :scores="scores" :selected="sel"/>
  <div class="transport">
    <button class="icon" @click="seek(0)" title="回到开头"><SkipBack/></button>
    <button class="play" @click="toggle" :disabled="!tr" title="播放或暂停 · 空格"><Pause v-if="playing"/><Play v-else/></button>
    <button class="icon" :class="{selected:loop}" @click="loop=!loop" title="循环"><Repeat2/></button>
    <div class="time">{{clock(pos,true)}} <small>/ {{clock(len)}}</small></div>
    <select class="rate" v-model.number="rate" title="预览速度" @input.stop @change.stop><option v-for="v in [.25,.5,.75,1,1.25]" :value="v">{{v}}×</option></select>
    <div class="spacer"></div>
    <button class="ab" @click="range('a')" title="在当前位置标记起点">A {{clock(a,true)}}</button>
    <button class="ab" @click="range('b')" title="在当前位置标记终点">B {{clock(end,true)}}</button>
    <button class="icon" title="清除区间" @click="resetRange"><RotateCcw/></button>
  </div>
 </section>
 <section class="tracks" @wheel="wheel">
  <div class="tools"><button class="accent" @click="add()"><Plus/>导入分轨</button>
   <button class="ai-button" @click="openAI" title="从完整歌曲分离人声与乐器"><AudioLines/>AI 分轨</button>
   <span class="sub count">{{tracks.length}} / 16</span>
   <div class="group">
    <button class="icon" :disabled="!undo.length" @click="restore()" title="撤销 · Ctrl+Z"><Undo2/></button>
    <button class="icon" :disabled="!redo.length" @click="restore(true)" title="重做 · Ctrl+Y"><Redo2/></button>
   </div>
   <div class="group">
    <button :disabled="!canSplit" @click="split" title="在播放头切开选中音轨 · S"><Scissors/>切开</button>
    <button :disabled="tracks.length<2" @click="showMerge" title="合并已有音轨"><Merge/>合并</button>
    <button :disabled="!tr" class="danger" @click="removeTrack" title="删除选中音轨 · Delete"><Trash2/>删除</button>
   </div>
   <div class="spacer"></div>
   <label class="master" title="当前歌曲总音量，试听和保存均生效。双击归零" @dblclick.prevent="unity">
    <Volume2 :size="16"/>总音量
    <input type="range" aria-label="总音量" min="-40" max="12" step=".5" :value="song.master" @input="gain($event,true)" @change="finishControl">
    <output>{{song.master.toFixed(1)}} dB</output>
   </label>
   <button @click="panel='pack'">{{Number((+song.bpm).toFixed(3))}} BPM</button>
   <button class="icon" @click="snap=!snap" :class="{selected:snap}" title="吸附到十六分音符"><Magnet/></button>
   <button class="icon" @click="zoomAt(.5)" :disabled="zoom<=1" title="缩小 · Ctrl + 滚轮"><ZoomOut/></button>
   <button class="zoom" @click="zoomAt(1/zoom)" title="显示全曲">{{Number(zoom.toFixed(2))}}×</button>
   <button class="icon" @click="zoomAt(2)" :disabled="zoom>=64||!tr" title="放大 · Ctrl + 滚轮"><ZoomIn/></button>
  </div>
  <div class="scroll" ref="scroller">
   <div class="strip" :style="{width:(172+width*zoom)+'px'}">
    <div class="row ruler"><div class="head">声部与监听</div>
     <div class="line" ref="ruler" @pointerdown="scrub">
      <span v-for="t in ticks" :style="{left:t/len*100+'%'}">{{clock(t,ticks[1]<1)}}</span>
      <div v-if="len" class="needle" :style="{left:pos/len*100+'%'}"></div>
     </div>
    </div>
    <template v-for="(t,i) in tracks" :key="t.id">
     <div class="row track" :class="{chosen:sel===i}" :style="{'--t':color(i)}">
       <div class="head" @click="choose(i)">
        <b class="truncate">{{t.label}}</b>
        <button @click.stop="monitor(t,'mute')" :class="{muted:t.mute}" title="静音">M</button>
        <button @click.stop="monitor(t,'solo')" :class="{solo:t.solo}" title="独奏">S</button>
        <small v-if="dragging?.index===i" class="dragtime">偏移 {{Math.round(dragging.offset*1000)}} ms</small>
        <small v-else>{{info.names[t.inst]}} · {{t.legacy?'游戏自动':modes[t.mode]}}</small>
       </div>
       <div class="line" @pointerdown="dragTrack($event,i)" :style="{opacity:t.mute?.38:1}" :class="{dragging:dragging?.index===i}" title="单击定位 · 左右拖动音轨 · Shift 拖动播放头 · Ctrl + 滚轮缩放">
        <Wave :tr="t" :score="scores[i]" :tint="color(i)" :len="len" :zoom="zoom" :offset="dragging?.index===i?dragging.offset:t.offset"/>
        <div class="clip" :style="{left:(dragging?.index===i?dragging.offset:t.offset)/len*100+'%',width:t.meta.seconds/len*100+'%'}"></div>
       </div>
     </div>
     <template v-if="sel===i&&t.mode!=='auto'">
      <div class="row action" v-for="(text,k) in actions" :key="k">
       <div class="head" :class="{chosen:target===k}" @click="target=k"><span>{{text}}</span><small>{{laneLabels[info.lane[k]]}}</small></div>
       <div class="line" @pointerdown="target=k;scrub($event)" @dblclick="target=k;apply(point($event))">
        <div class="mask" v-if="t.mode==='assist'" v-for="r in intervals.filter(m=>!m[2]||m[2]===info!.lane[k])" :style="{left:(r[0]+t.offset)/len*100+'%',width:(r[1]-r[0])/len*100+'%'}"></div>
        <i v-for="h in score.filter(v=>v.k===k)" :class="{edited:t.mode==='custom'||t.manual.includes(h),marked:manual===h}" :style="{left:(h.t+t.offset)/len*100+'%',opacity:.5+.5*h.s}" :title="text+' · '+clock(h.t+t.offset,true)" @pointerdown.stop="dragHit($event,h)" @dblclick.stop @contextmenu.prevent="del(h)"></i>
       </div>
      </div>
     </template>
    </template>
    <div class="overlay" v-if="len">
      <div class="selection" v-if="loop" :style="{left:a/len*100+'%',width:(end-a)/len*100+'%'}"></div>
      <div class="needle" :style="{left:pos/len*100+'%'}"></div>
    </div>
   </div>
   <div v-if="!tr" class="empty">
    <AudioLines :size="30"/><b>拖入 Mod 文件夹或音频分轨</b>
    <span>BandPack.xml · 旧工程 JSON · WAV · FLAC · MP3 · OGG</span>
    <div class="flex"><button class="primary" @click="add()"><Upload/>选择文件</button><button @click="add('duet')" title="小提琴和萨克斯二重奏">试听 Harbour Lights</button><button v-if="info.demo" @click="add('demo')">试听 Night Watch</button></div>
   </div>
  </div>
 </section>
 <aside class="inspector">
  <div class="tabs"><button :class="{current:panel==='track'}" @click="panel='track'">声部与动作</button><button :class="{current:panel==='pack'}" @click="panel='pack'">曲包设置</button></div>
  <div class="pad" v-if="panel==='pack'">
   <h3>曲包信息</h3>
   <label>名称<input v-model="project.title"></label>
   <label>曲包 ID<input v-model="project.id" maxlength="48"></label>
   <label>版本<input v-model="project.version"></label>
   <label>编码音质<select v-model="project.quality"><option value="small">精简 · 16 kHz</option><option value="normal">标准 · 24 kHz</option><option value="high">高音质 · 44.1 kHz</option></select></label>
   <p>更改音质会重新编码全部声部。保留当前选项时，未修改的 OGG 原样保留。静音与独奏只影响监听。</p>
   <hr><h3>当前歌曲 <button class="icon danger" @click="removeSong" title="移除歌曲"><Trash2/></button></h3>
   <label>曲名<input v-model="song.title"></label>
   <div class="pair"><label>BPM<input type="number" v-model.number="song.bpm" min="20" max="400"/></label>
   <label>听音范围<input type="number" v-model.number="song.range" min="1"></label></div>
   <p>保存时会按实际时长微调 BPM，使总拍数为整数。原音频速度不变。</p>
   <label>来源与署名<input v-model="song.source" placeholder="作者、许可或网址"></label>
   <label class="cache"><input type="checkbox" v-model="cacheSources">在本机缓存本次编码的原始素材</label>
   <p>缓存不随 Mod 分发。缺少缓存时使用成品 OGG，重新压缩前会提示。</p>
   <p v-if="path" class="location">当前文件<br>{{path}}</p>
   <p v-if="backup" class="location">本次打开后首次保存前的备份<br>{{backup}}</p>
  </div>
  <div v-else-if="!tr" class="empty help"><SlidersHorizontal :size="26"/><b>还没有声部</b><p>添加分轨后，在这里分配乐器、调节音量和编辑动作。</p></div>
  <div v-else class="pad">
    <h3><span class="led" :style="{background:color(sel)}"></span><span class="truncate">{{tr.label}}</span><div class="spacer"></div>
     <button class="icon" title="上移" @click="move(-1)"><ArrowUp/></button>
     <button class="icon" title="下移" @click="move(1)"><ArrowDown/></button>
     <button class="icon danger" title="移除音轨" @click="removeTrack"><Trash2/></button>
    </h3>
    <div class="sources"><div v-for="name in tr.names" class="truncate sub" :title="name">{{name}}</div></div>
    <div v-if="tr.md5" class="digest" :title="'已保存的 OGG · MD5 '+tr.md5">{{tr.encoded?'Studio 编码':'已有 OGG'}} · MD5 {{tr.md5.slice(0,10)}}…</div>
    <div class="pair"><label>声部名<input :value="tr.label" @input="beginControl($event);tr.label=($event.target as HTMLInputElement).value" @change="finishControl" @blur="finishControl"></label><label>乐器<select :value="tr.inst" @change="rescan(($event.target as HTMLSelectElement).value);($event.target as HTMLSelectElement).value=tr.inst"><option v-for="(name,k) in info.names" :value="k">{{name}}</option></select></label></div>
    <label>音量 <output>{{tr.db}} dB</output><input type="range" min="-40" max="12" step=".5" :value="tr.db" @input="gain($event)" @change="finishControl"/></label>
    <label>偏移（毫秒）<input type="number" step="10" :min="Math.min(0,Math.ceil(1-tr.meta.seconds*1000))" :value="Math.round((dragging?.offset??tr.offset)*1000)" @change="inputOffset"></label>
    <div class="pair fades">
     <label>淡入（毫秒）<input type="number" min="0" :max="Math.round(tr.meta.seconds*1000)" step="50" :value="Math.round((tr.edit?.fadeIn||0)*1000)" @change="fade($event,'fadeIn')"></label>
     <label>淡出（毫秒）<input type="number" min="0" :max="Math.round(tr.meta.seconds*1000)" step="50" :value="Math.round((tr.edit?.fadeOut||0)*1000)" @change="fade($event,'fadeOut')"></label>
    </div>
    <div class="pair edits">
     <button @click="duplicate" title="原位复制音轨 · Ctrl+D"><CopyPlus/>复制轨</button>
     <button @click="trim" :disabled="!a&&!b" title="仅保留本轨与 A–B 重叠的部分，位置不变"><Crop/>保留 A–B</button>
    </div>
    <button class="wide" @click="add('audio',true)"><Plus/>合入同一声部</button>
    <hr><h3>动作模式</h3>
    <div class="modes"><button v-for="(label,mode) in modes" :class="{selected:tr.mode===mode}" @click="setMode(mode)">{{label}}</button></div>
    <p v-if="tr.legacy">保留游戏实时分析。预览动作仅供参考，选择模式或重新分析后才会写入动作谱。</p>
    <p v-else>{{modeHint}}</p>
    <div class="stats"><span>{{score.length}} 个动作点</span><span>{{tr.meta.tempo||'—'}} BPM 估计</span></div>
    <template v-if="tr.mode!=='custom'">
     <label>识别灵敏度 <output>{{tr.sensitivity}}%</output><input type="range" min="0" max="100" :value="tr.sensitivity" @input="beginControl($event);tr.sensitivity=Number(($event.target as HTMLInputElement).value)" @change="finishControl"></label>
     <button class="wide" @click="rescan()"><RotateCcw/>重新分析</button>
    </template>
    <template v-if="tr.mode!=='auto'">
     <label>基础动作<select v-model="target"><option v-for="(text,k) in actions" :value="k">{{text}}</option></select></label>
     <label>力度 <output>{{Math.round(power*100)}}%</output><input type="range" min=".01" max="1" step=".01" v-model.number="power"></label>
     <button class="wide accent" @click="apply(pos)"><Plus/>在播放头添加</button>
     <div class="pair" v-if="manual"><button @click="apply(manual!.t+tr.offset,manual)">更新选中点</button><button @click="del(manual!)">删除选中点</button></div>
     <h3>A–B 区间</h3>
     <div class="pair"><button @click="copyRange"><Copy/>复制</button><button :disabled="!clipboard.length" @click="paste"><ClipboardPaste/>粘贴</button></div>
     <button class="wide" @click="adjust">统一为当前力度</button>
     <template v-if="tr.mode==='assist'"><button class="wide" @click="block">屏蔽区间内自动动作</button>
     <button v-if="intervals.length" class="wide" @click="stamp();tr.exclude=[]">清除所有屏蔽</button></template>
     <button v-else class="wide" @click="toCustom">从自动谱复制</button>
    </template>
    <button class="wide" v-if="tr.inst==='btsticks'" @click="midi"><Drum/>导入鼓轨 MIDI</button>
    <p v-if="tr.inst==='btviolin'||tr.inst==='btsax'">动作谱需乐队 Mod 0.8.4+，旧版 0.8.0–0.8.3 按音频自动演奏。切换乐器不会改变音色。</p>
    <p v-else>动作只影响演奏姿态，不改变音频。长曲请配合本体 0.7.1 或更新版使用。</p>
  </div>
 </aside>
 <footer>
  <span v-if="longSongs.length" class="long-song" role="status" :title="longSongs.map(s=>s.title+' · '+clock(duration(s),true)).join('\n')">{{sample(len)>300?'当前歌曲':longSongs.length+' 首歌'}}超过 300 秒，内存占用较高，需模组 0.7.1+</span>
  <span :class="{error}" :title="msg">{{msg||'拖动波形移动音轨　·　Ctrl + 滚轮缩放　·　空格播放　·　S 切开'}}</span><div class="spacer"></div><span>STUDIO {{studioVersion}}　/　OGG VORBIS</span>
 </footer>
 <div class="veil" v-if="busy||result||error||pending||notes.length||merging||ai">
  <div class="dialog ai-transfer" v-if="busy&&separating&&transfer" role="dialog" aria-label="AI 分轨扩展下载">
   <b><AudioLines/>{{cancelling?'正在取消…':downloadTitle}}</b>
   <div class="transfer-row"><strong>总下载进度</strong><em>{{fraction(transfer)}}%</em></div>
   <progress aria-label="总下载进度" :value="transfer.received" :max="transfer.total"/>
   <div class="transfer-row"><span>{{mb(transfer.received)}} MB / {{mb(transfer.total)}} MB</span><small>{{transfer.route?transfer.route+' · ':''}}含已缓存部分</small></div>
   <section v-if="transfer.current">
    <div class="transfer-row"><strong>{{transfer.current.label}}</strong><span>文件 {{transfer.current.index}} / {{transfer.current.count}}</span></div>
    <progress aria-label="当前文件进度" :value="transfer.current.received" :max="transfer.current.total"/>
    <div class="transfer-row"><span>{{mb(transfer.current.received)}} MB / {{mb(transfer.current.total)}} MB</span><span>{{fraction(transfer.current)}}%</span></div>
   </section>
   <div class="transfer-row"><small>取消后保留已下载的文件</small><button @click="cancelAI" :disabled="cancelling">取消</button></div>
  </div>
  <div class="dialog" v-else-if="busy"><AudioLines/><b>{{cancelling&&separating?'正在取消…':busy}}</b>
    <template v-if="separating"><progress v-if="percent>=0" :value="percent" max="100"/><button @click="cancelAI" :disabled="cancelling">取消</button></template>
  </div>
  <div class="dialog ai-dialog" v-else-if="ai" role="dialog" aria-label="AI 分轨" @input.stop @change.stop>
    <b><AudioLines/> {{ai.items?'选择导入的声部':'AI 分轨'}}</b>
    <p class="location">{{ai.name}}</p>
    <template v-if="!ai.items">
      <p>在本机分离人声、吉他、贝斯、鼓组、钢琴和其他伴奏。鼓件分析用于生成底鼓和军鼓动作。</p>
      <p v-if="!ai.installed">{{ai.remaining?'还需下载约 '+mb(ai.remaining)+' MB。':'下载缓存已就绪。'}}安装时请预留 11 GiB。需要支持 CUDA 12.8 的 NVIDIA 显卡和驱动。歌曲不会上传。</p>
      <p v-else>分轨环境已就绪，使用 NVIDIA 显卡离线处理。</p>
      <small>扩展安装在程序旁</small><code class="location">{{ai.folder}}</code>
      <div class="flex"><button @click="ai=undefined">取消</button><button class="primary" @click="separate">{{ai.installed?'开始分轨':'下载并开始分轨'}}</button></div>
    </template>
    <template v-else>
      <p>极弱声部默认不选。其他伴奏默认分配给键盘，可改为其他乐器。导入后可撤销。</p>
      <div class="stem-list">
        <div v-for="part in ai.items" :key="part.token">
          <label><input type="checkbox" v-model="part.enabled">{{part.label}}</label>
          <small>{{part.level.toFixed(1)}} dB</small>
          <select v-model="part.inst" :disabled="!part.enabled" :aria-label="part.label+'对应乐器'">
            <option v-for="(name,k) in info.names" :key="k" :value="k">{{name}}</option>
          </select>
        </div>
      </div>
      <small>{{tracks.length + selectedStems.length}} / 16 个声部 · 电平相对原曲</small>
      <div class="flex"><button @click="ai=undefined">取消</button><button class="primary" :disabled="!selectedStems.length||tracks.length+selectedStems.length>16" @click="add('ai')">导入 {{selectedStems.length}} 轨</button></div>
    </template>
  </div>
  <div class="dialog merge" v-else-if="merging" role="dialog" aria-label="合并音轨" @input.stop @change.stop>
    <b>合并到「{{tr.label}}」</b>
    <p>按时间轴位置和音量混合，保留{{info.names[tr.inst]}}声部。静音与独奏只影响监听。</p>
    <div class="options">
     <label v-for="t in remaining" :key="t.id"><input type="checkbox" v-model="others" :value="t.id"><span class="truncate">{{t.label}}</span><small>{{info.names[t.inst]}} · {{t.db}} dB</small></label>
    </div>
    <p>同乐器的动作会合并，含手动编辑时转成自定义谱。其他乐器只合入音频，可撤销。</p>
    <div class="flex"><button @click="merging=false">取消</button><button class="primary" :disabled="!others.length" @click="mergeTracks">合并 {{others.length+1}} 轨</button></div>
  </div>
  <div class="dialog warn" v-else-if="pending" role="alertdialog" aria-label="再次压缩音频">
    <b>再次压缩可能降低音质</b>
    <p>下列声部使用已压缩的音频。继续会重新编码，建议优先使用原始无损素材。</p>
    <div class="risk" v-for="item in pending.warnings"><strong>{{item.song}} · {{item.track}}</strong>
      <small>{{item.name}} · {{item.known?'MD5 匹配 Studio 编码记录':'已有压缩音频，来源未确认'}}</small>
      <code>MD5 {{item.md5}}</code>
    </div>
    <p>本次编码 {{pending.encoded}} 轨，其余 {{pending.reused}} 轨保持原样。</p>
    <p class="location">{{pending.folder}}</p>
    <div class="flex"><button class="primary" @click="cancelWrite">取消</button><button class="danger" @click="confirmWrite">继续编码</button></div>
  </div>
  <div class="dialog" v-else-if="notes.length"><b>工程已打开</b><p v-for="note in notes">{{note}}</p><button class="primary" @click="notes=[]">知道了</button></div>
  <div class="dialog" v-else-if="result"><CheckCircle2/><b>{{result.saved?'Mod 已保存':'本地精简版已生成'}} · {{(result.size/1e6).toFixed(2)}} MB</b><p>{{result.summary}}</p><p class="location">{{result.folder}}</p><p v-for="s in result.report">{{s}}</p><button class="primary" @click="result=null">完成</button></div>
  <div class="dialog ai-dialog ai-failure" v-else-if="issue" role="alertdialog" aria-label="AI 分轨诊断">
   <b>{{issue.error}}</b>
   <p class="location">{{issue.reason}}</p><p>{{issue.hint}}</p>
   <button class="report-toggle" :aria-expanded="reportOpen" @click="reportOpen=!reportOpen">{{reportOpen?'收起详细信息':'查看详细信息'}}</button>
   <textarea v-if="reportOpen" ref="reportText" readonly spellcheck="false" aria-label="诊断信息" :value="issue.report" @keydown.stop></textarea>
   <small>复制内容已尝试隐藏本地路径和凭据。建议先检查再分享，不会自动上传音频或报告。</small>
   <small v-if="copyStatus" role="status">{{copyStatus}}</small>
   <div class="flex"><button @click="notice('')">关闭</button><button class="primary" @click="copyReport"><Copy/>复制给 AI</button></div>
  </div>
  <div class="dialog" v-else><b>操作未完成</b><p>{{msg}}</p><button @click="notice('')">关闭</button></div>
 </div>
</div>
</template>
