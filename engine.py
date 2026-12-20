"""Offline analysis and versioned, non-overwriting Band Together export."""
import math
from pathlib import Path
import re
import subprocess
import tempfile
import wave
import xml.etree.ElementTree as ET

import imageio_ffmpeg
import numpy as np
from scipy.signal import find_peaks, correlate

PRESETS = {"small": (16000, 1), "normal": (24000, 2), "high": (44100, 4)}
ACTIONS = {
    "guitar": {"down":"下扫", "up":"上扫", "pluck":"拨弦"},
    "btbass": {"pluck":"拨弦", "shift":"换把"},
    "btkeys": {"keyL":"左手落键", "keyR":"右手落键"},
    "btmic": {"nod":"点头", "raise":"抬头", "lower":"低头"},
    "btsticks": {"kick":"底鼓", "snare":"军鼓", "hat":"踩镲", "tom":"通鼓", "crash":"吊镲"},
    "harmonica": {"blow":"吹奏", "rest":"休止"},
    "accordion": {"pull":"拉伸", "push":"压缩"},
    "btviolin": {"bowDown":"下弓", "bowUp":"上弓", "shift":"换把"},
    "btsax": {"upperKey":"上把按键", "lowerKey":"下把按键"}
}
LANE = dict(kick="foot", snare="left", crash="left", hat="right", tom="right",
            bowDown="right", bowUp="right", upperKey="left", lowerKey="right",
            keyL="left", keyR="right", shift="left", down="right", up="right", pluck="right",
            nod="head", lower="head", blow="body", rest="body", pull="body", push="body", **{"raise":"head"})
MIDI = {35:"kick",36:"kick",37:"snare",38:"snare",40:"snare",42:"hat",44:"hat",
        46:"hat",49:"crash",51:"hat",52:"crash",55:"crash",57:"crash",59:"hat",
        **{k:"tom" for k in (41,43,45,47,48,50)}}

def midi_hits(path):
    import mido
    hits = {}
    t = 0
    for msg in mido.MidiFile(path):
        t += msg.time
        if msg.type != "note_on" or not msg.velocity or msg.note not in MIDI: continue
        target = MIDI[msg.note]
        key = (round(t, 4), LANE[target])
        s = round(msg.velocity/127, 4)
        if key not in hits or hits[key]["s"] < s:
            hits[key] = dict(t=key[0], k=target, s=s)
    if not hits: raise ValueError("未找到通用 MIDI 鼓音符，请使用单独的鼓轨 MIDI")
    return list(hits.values())

def ff(args, data=None):
    p = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", *args],
                       input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), timeout=150)
    if p.returncode: raise ValueError(p.stderr.decode("utf8","replace")[-480:])
    return p.stdout

def decode(path, rate=24000):
    raw = ff(["-protocol_whitelist","file,pipe","-i",str(path),"-map","0:a:0",
              "-ac","1","-ar",str(rate),"-f","f32le","pipe:1"])
    x = np.frombuffer(raw, "<f4")
    if not len(x) or not np.isfinite(x).all(): raise ValueError(f"无有效音频 {path}")
    return x

def peak(x):
    return float(np.max(np.abs(x), initial=0))

def active(x, rate):
    n = rate // 40
    peaks = np.abs(np.pad(x,(0,-len(x)%n))).reshape(-1,n).max(axis=1)
    indices = np.where(peaks >= max(.001, min(.009, float(peaks.max())*.025)))[0]
    if not len(indices): return []
    return [[int(a[0])*n/rate, min(int(a[-1]+1)*n,len(x))/rate]
            for a in np.split(indices,np.where(np.diff(indices)>31)[0]+1)]

def pitch_targets(x, ids):
    # Compare local period with the median voiced frequency, ignoring unvoiced consonants.
    samples = np.pad(x[::3],(160,320))
    pitches = []
    for i in ids:
        y = samples[i*80:i*80+320]
        ac = np.correlate(y, y, "full")[319:]
        p = find_peaks(ac[10:108])[0]+10
        lag = p[ac[p].argmax()] if len(p) else 0
        pitches.append(8000/lag if lag and ac[lag] > ac[0]*.38 else 0)
    ref = np.median([h for h in pitches if h] or [1])
    return ["raise" if h>ref*1.17 else "lower" if 0<h<ref*.86 else "nod" for h in pitches]

def analyse(x, inst, sensitivity=50):
    # 10 ms hop. Frequency bands are measured on 40 ms Hann windows.
    y = np.pad(x,(480,960))
    win = np.hanning(960).astype("f")
    frames = np.lib.stride_tricks.sliding_window_view(y, 960)[::240][:math.ceil(len(x)/240)]
    bands = []
    for i in range(0,len(frames),512):
        spec = np.abs(np.fft.rfft(frames[i:i+512]*win))
        bands.append(np.stack([np.linalg.norm(spec[:,a:b],axis=1)
                              for a,b in [(1,5),(5,7),(7,13),(13,80),(80,230),(230,470)]],axis=1))
    power = np.concatenate(bands)
    flux = np.maximum(0, power-np.pad(power,((2,0),(0,0)))[:-2]*.97)
    env = flux.sum(axis=1)
    tempo = 0
    if len(env)>210 and env.max()>0:
        ac = correlate(env-env.mean(),env-env.mean(),mode="full",method="fft")[len(env)-1:]
        # Include half beats and double beats so strong subdivisions do not
        # dominate the pulse. Refine peaks on the original 10 ms grid.
        lags=np.arange(31,101)
        def nearby(delay):
            idx=np.rint(delay).astype(int)
            return np.maximum.reduce([ac[idx+i] for i in (-1,0,1)])
        scores=(ac[lags]+.64*nearby(lags/2)+.32*nearby(2*lags))
        scores*=np.exp(-.5*(np.log2(6000/lags/115)/.65)**2)
        lag=lags[scores.argmax()]
        if ac[lag]>.04*ac[0]:
            lo=max(1,lag*2-3)
            j=lo+np.argmax(ac[lo:lag*2+4])
            a,b,c=ac[j-1:j+2]
            offset=np.clip(.5*(a-c)/(a-2*b+c),-.5,.5) if a-2*b+c!=0 else 0
            tempo=round(float(12000/(j+offset)),2)
    hits = []
    threshold = .31 - .0027*float(sensitivity)
    def indices(values,gap):
        base = max(float(np.percentile(values,98)),float(values.max())*.15,1e-6)
        ids = find_peaks(np.r_[0,values,0],distance=gap, prominence=base*threshold)[0]-1
        return ids, base
    def hit(i,k,v):
        hits.append(dict(t=round(int(i)*.01,3), k=k, s=round(min(1,max(.18,float(v))),3)))
    if inst=="btsticks":
        norm = flux/np.maximum(np.percentile(flux,99,axis=0), max(.015*float(flux.max()),1e-6))
        for col,gap in [(0,8),(2,9),(5,7)]:
            ids,base = indices(norm[:,col],gap)
            for i in ids:
                low,mid,snap,body,edge,top = norm[i]
                if col==0: k="kick"
                elif col==2: k="tom" if mid>snap and edge<.45 else "snare"
                else: k="crash" if top>1.75 and edge>.85 else "hat"
                hit(i,k,norm[i,col]/base)
    elif inst=="btviolin":
        # Attack cues alternate bow direction. Continue bowing through long notes
        # but do not insert reversal cues into gaps between phrases.
        ids,base=indices(env,12)
        for start,end in active(x,24000):
            first,last=math.floor(start*100),math.ceil(end*100)
            notes=ids[ids.searchsorted(first):ids.searchsorted(last)]
            if not len(notes) or notes[0]-first>12:notes=np.r_[first,notes]
            down=True
            for j,i in enumerate(notes):
                stop=notes[j+1] if j+1<len(notes) else last
                strength=max(.45,env[i]/base)
                if j and j%4==0:hit(i,"shift",strength)
                for cue in range(i,stop,200):
                    hit(cue,"bowDown" if down else "bowUp",strength)
                    down=not down
    else:
        ids,base = indices(env, {"btmic":32,"accordion":42,"harmonica":24,"btbass":15,"btsax":11}.get(inst,11))
        keys = pitch_targets(x,ids) if inst=="btmic" else list(ACTIONS[inst])
        for j,i in enumerate(ids):
            target = keys[j%len(keys)]
            if inst=="btbass" and j%5!=4: target="pluck"
            if inst=="harmonica": target="blow"
            hit(i,target,env[i]/base)
        if inst=="harmonica":
            for _,end in active(x,24000):
                if end<len(x)/24000: hit(round(end*100),"rest",1)
    unique = {}
    for h in sorted(hits,key=lambda a:a["s"]):
        unique[h["t"],LANE[h["k"]]]=h
    return dict(auto=sorted(unique.values(),key=lambda h:h["t"]),tempo=tempo)

def number(x,minimum,maximum,field):
    if type(x) not in (int,float) or not minimum<=x<=maximum:
        raise ValueError(f"{field} 应在 {minimum} 到 {maximum} 之间")
    return x

def time_value(x,field,minimum=0):
    if type(x) not in (int,float) or not math.isfinite(x) or x<minimum:
        raise ValueError(f"{field} 无效")
    return x

def name_of(x):
    if not isinstance(x,str) or not x.strip() or re.search(r'[\x00-\x1f]',x):
        raise ValueError("名称不能为空或含控制字符")
    return x.strip()

def fade(samples, first, rate, start, end):
    # Times are in source coordinates. A cut through a ramp keeps its slope.
    a=round(time_value(start,"淡化起点",-math.inf)*rate)
    b=round(time_value(end,"淡化终点",-math.inf)*rate)
    if a==b:return
    lo=max(0,min(len(samples),min(a,b)-first))
    hi=max(0,min(len(samples),max(a,b)-first))
    if a<b:samples[:lo]=0
    else:samples[hi:]=0
    samples[lo:hi]*=(np.arange(lo,hi,dtype='f')+(first-a))/(b-a)

def mix_sources(tokens,sources,rate,edit=None):
    """Render the same lossless edit list for preview, analysis and encoding."""
    edit=edit or {}
    layers=edit.get('layers',[{} for _ in tokens])
    if len(layers)!=len(tokens) or not 1<=len(tokens)<=32:
        raise ValueError("每个声部需要 1 至 32 个音源片段")
    y=np.zeros(round(time_value(edit.get('span',0),'声部时长')*rate),'f')
    for token,layer in zip(tokens,layers):
        layer=layer or {}
        x=decode(sources[token],rate)
        first=round(time_value(layer.get('begin',0),"素材起点")*rate)
        at=time_value(layer.get('at',0),"片段位置")
        duration=time_value(layer.get('seconds',len(x)/rate),"片段时长")
        # Round shared endpoints once, including when exporting at 16 or 44.1 kHz.
        dest=round(at*rate)
        size=round((at+duration)*rate)-dest
        if dest+size>len(y):y=np.pad(y,(0,dest+size-len(y)))
        piece=x[first:first+size]*10**(number(layer.get('db',0),-240,120,"片段增益")/20)
        for a,b in layer.get('fades',[]):fade(piece,first,rate,a,b)
        y[dest:dest+len(piece)]+=piece
    if not len(y):raise ValueError("音频片段为空")
    seconds=len(y)/rate
    fade(y,0,rate,0,min(seconds,time_value(edit.get('fadeIn',0),"淡入")))
    fade(y,0,rate,seconds,seconds-min(seconds,time_value(edit.get('fadeOut',0),"淡出")))
    return y

def render(tr, sources, rate, count):
    output=np.zeros(count,"f")
    start=round(time_value(tr["offset"],"偏移",-math.inf)*rate)
    db=number(tr["db"],-60,12,"音量")+number(tr.get("master",0),-40,12,"总音量")
    db-=number(tr.get('baseMaster',0),-40,12,'已应用总音量')
    x=mix_sources(tr["files"],sources,rate,tr.get('edit'))
    size=min(len(x)-max(-start,0),count-max(start,0))
    if size>0:output[max(start,0):max(start,0)+size]=x[max(0,-start):max(0,-start)+size]*10**(db/20)
    if not active(output,rate): raise ValueError(tr["label"]+" 全程静音或音量过低")
    return output

def write_motion(part,tr,duration,bpm):
    mode=tr["mode"]
    if mode not in ("auto","assist","custom"): raise ValueError("动作模式无效")
    motion=ET.SubElement(part,"Motion",mode=mode,version="1")
    used=set()
    for h in sorted(tr["resolved"],key=lambda v:v["t"]):
        t=number(h["t"],0,duration,"动作时间")
        if t>=duration: raise ValueError("动作点超出歌曲")
        k=h["k"]
        if k not in ACTIONS[tr["inst"]]: raise ValueError("乐器和动作不匹配")
        beat=f"{t*bpm/60:.12f}"
        pair=LANE[k],beat
        if pair in used: raise ValueError("同一肢体同一时间存在多个动作")
        used.add(pair)
        ET.SubElement(motion,"Hit",beat=beat,limb=LANE[k],target=k,
                      strength=str(number(h["s"],.001,1,"力度")))

def xml(path,root):
    ET.indent(root)
    ET.ElementTree(root).write(path,encoding="utf-8",xml_declaration=True)

def encode_track(path,x,rate,quality,duration):
    ff(["-f","f32le","-ar",str(rate),"-ac","1","-i","pipe:0","-c:a","libvorbis","-q:a",str(quality),str(path)],x.astype("<f4").tobytes())
    decoded=decode(path,rate)
    if abs(len(decoded)-len(x))>rate*.025: raise ValueError(f"{path.name} 转码后长度异常")
    ranges=active(decoded[:len(x)],rate)
    if not ranges: raise ValueError(f"{path.name} 转码后无有效发声区间")
    return ",".join(f"{a:.6f}-{math.floor(min(b,duration-1e-7)*1e6)/1e6:.6f}" for a,b in ranges)

def export(project,sources,parent):
    pack=name_of(project["title"])
    slug=project["id"]
    if not re.fullmatch("[a-z0-9_-]{1,48}",slug): raise ValueError("曲包 ID 只能用小写英文、数字、下划线和短横线，最多 48 位")
    version=project["version"]
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){1,3}",version): raise ValueError("版本格式应类似 1.0.0")
    rate,quality=PRESETS[project["quality"]]
    if not project["songs"]: raise ValueError("没有歌曲")
    dest=Path(parent)/("BandTogether_"+slug)
    if dest.exists(): raise ValueError(f"{dest.name} 已存在，请更换输出位置或曲包 ID")
    manifest=ET.Element("contentpackage",name=pack,modversion=version,corepackage="False",gameversion="1.15.38.1")
    ET.SubElement(manifest,"Item",file="%ModDir%/Multiplayer.xml")
    ET.SubElement(manifest,"Other",file="%ModDir%/BandPack.xml")
    root=ET.Element("BandPack")
    songs=ET.SubElement(root,"Songs")
    report=[]
    ids=set()
    with tempfile.TemporaryDirectory(dir=parent,prefix=".studio-") as tmp:
        folder=Path(tmp)/dest.name
        folder.mkdir()
        for song in project["songs"]:
            title=name_of(song["title"])
            sid=song["id"]
            if not re.fullmatch("[a-z0-9_-]{1,48}",sid) or sid in ids: raise ValueError("歌曲 ID 无效或重复")
            ids.add(sid)
            tracks=song["tracks"]
            if not 1<=len(tracks)<=16: raise ValueError(title+" 需要 1–16 条音轨")
            n=round(time_value(song["length"],"歌曲时长",.15)*rate)
            duration=n/rate
            if duration>300:report.append(f"{title} 超过 300 秒，长曲会占用更多内存，游戏需 Band Together 0.7.1 或更新版。")
            requested=number(song["bpm"],20,400,"BPM")
            beats=max(math.ceil(duration/3),min(math.floor(duration*400/60),round(duration*requested/60)))
            bpm=beats*60/duration
            entry=ET.SubElement(songs,"Song",song=f"{slug}-{sid}",title=title,bpm=str(bpm),beats=str(beats),
                                range=str(number(song["range"],1,100000,"听音范围")))
            if song.get("source"): entry.set("source",name_of(song["source"]))
            parts=ET.SubElement(entry,"Parts")
            mix=np.zeros(n,"f")
            highest=0
            for tr in tracks:
                tr['master']=song.get('master',0)
                x=render(tr,sources,rate,n)
                highest=max(highest,peak(x))
                mix+=x
            scale=min(1,.92/max(peak(mix),highest,1e-9))
            if scale<1: report.append(f"{title} 整体降低 {-20*math.log10(scale):.1f} dB 防止削波")
            report.append(f"{title} · {duration:.3f} 秒 · {beats} 拍 · {bpm:.4f} BPM")
            used=set()
            for i,tr in enumerate(tracks):
                inst=tr["inst"]
                if inst not in ACTIONS: raise ValueError("未知乐器")
                pid=("lead-" if inst not in used else f"part-{i+1}-")+inst
                used.add(inst)
                rel=f"Music/song-{len(ids):02d}/{pid}.ogg"
                path=folder/rel
                path.parent.mkdir(exist_ok=True,parents=True)
                x=render(tr,sources,rate,n)*scale
                segments=encode_track(path,x,rate,quality,duration)
                part=ET.SubElement(parts,"Part",id=pid,instruments=inst,file=rel,label=name_of(tr["label"]),active=segments)
                write_motion(part,tr,duration,bpm)
                ET.SubElement(manifest,"Other",file="%ModDir%/"+rel)
        xml(folder/"BandPack.xml",root)
        xml(folder/"filelist.xml",manifest)
        xml(folder/"Multiplayer.xml",ET.Element("Items",songPackVersion=version))
        folder.rename(dest)
    return dict(folder=str(dest),report=report,size=sum(p.stat().st_size for p in dest.rglob("*") if p.is_file()))
