import {type Song,type Track,audible,duration} from './model'
const level=(t:Track,s:Song)=>audible(t,s)?.68*10**((t.db+s.master-(t.baseMaster??0))/20):0
export class Transport{
  ctx=new AudioContext({sampleRate:24000})
  buffers=new Map<string,AudioBuffer>()
  voices=new Map<string,{node:AudioBufferSourceNode,gain:GainNode}>()
  at=0
  start=0
  rate=1
  playing=false
  loopA=0
  loopB=0
  async cache(song:Song){
    for(const url of this.buffers.keys())if(!song.tracks.some(t=>t.meta.url===url))this.buffers.delete(url)
    for(const t of song.tracks){
      if(this.buffers.has(t.meta.url))continue
      const r=await fetch(t.meta.url)
      if(!r.ok)throw Error('无法打开试听缓存')
      const pcm=new Float32Array(await r.arrayBuffer())
      const b=this.ctx.createBuffer(1,pcm.length,24000)
      b.copyToChannel(pcm,0)
      this.buffers.set(t.meta.url,b)
    }
  }
  position(){
    const position=this.playing?this.at+Math.max(0,this.ctx.currentTime-this.start)*this.rate:this.at
    const span=this.loopB-this.loopA
    return span>0&&position>=this.loopB?this.loopA+(position-this.loopB)%span:position
  }
  mix(song:Song){
    for(const t of song.tracks){
      const channel=this.voices.get(t.id)
      if(channel)channel.gain.gain.setTargetAtTime(level(t,song),this.ctx.currentTime,.006)
    }
  }
  stop(){
    this.at=this.position()
    this.playing=false
    for(const v of this.voices.values()){v.node.stop();v.node.disconnect();v.gain.disconnect()}
    this.voices.clear()
  }
  play(song:Song,at:number,rate:number,loopA=0,loopB=0){
    this.stop()
    this.loopA=loopA;this.loopB=loopB
    this.at=at>=duration(song)?0:at
    this.rate=rate
    const repeat=loopB-loopA>=.05&&at<loopB
    const pending:(()=>void)[]=[]
    for(const t of song.tracks){
      const b=this.buffers.get(t.meta.url)
      if(!b||(!repeat&&this.at>=t.offset+b.duration))continue
      const node=this.ctx.createBufferSource(), gain=this.ctx.createGain()
      node.buffer=b;node.playbackRate.value=rate
      let offset=t.offset
      if(repeat){
        // Only allocate a padded buffer when the track does not cover the loop.
        if(offset>loopA||offset+b.duration<loopB){
          const padded=this.ctx.createBuffer(1,Math.ceil(loopB*24000),24000)
          const shift=Math.round(offset*24000)
          if(shift<padded.length)padded.copyToChannel(b.getChannelData(0).subarray(Math.max(0,-shift)),0,Math.max(0,shift))
          node.buffer=padded;offset=0
        }
        node.loopStart=loopA-offset;node.loopEnd=loopB-offset;node.loop=true
      }
      gain.gain.value=level(t,song)
      node.connect(gain).connect(this.ctx.destination)
      pending.push(()=>node.start(this.start+Math.max(0,offset-this.at)/rate,Math.max(0,this.at-offset)))
      this.voices.set(t.id,{node,gain})
    }
    this.start=this.ctx.currentTime+.025
    for(const start of pending)start()
    this.playing=true
  }
}
