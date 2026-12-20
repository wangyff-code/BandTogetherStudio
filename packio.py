"""Editable Mod format. Song and Part remain authoritative for game playback."""
from pathlib import Path
from copy import deepcopy
from dataclasses import dataclass, field
from collections import Counter
import hashlib, json, math, os, re, secrets, shutil, tempfile, time
import xml.etree.ElementTree as ET
import numpy as np

from engine import ACTIONS, LANE, PRESETS, name_of, number, time_value, peak, render, write_motion, xml, encode_track

DOCUMENTS = ('BandPack.xml', 'filelist.xml', 'Multiplayer.xml')
EDIT_KEYS = ('mode','sensitivity','manual','auto','custom','exclude','tempo','legacy','mute','solo')
LOSSY = {'.ogg','.mp3','.aac','.m4a','.opus'}
def uid():
    return secrets.token_hex(6)

def digest(file, algorithm='md5'):
    with file.open('rb') as f:
        return hashlib.file_digest(f,algorithm).hexdigest()

def parse(path):
    parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True,insert_pis=True))
    return ET.parse(path,parser).getroot()

def load_json(text):
    return json.loads(text,parse_constant=lambda x: number(float(x),0,1,"工程数值"))

def key(x):
    return json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False)

def path_for(folder,rel):
    # Both the existing files and all future writes must stay inside this Mod.
    parts=rel.replace('\\','/').split('/')
    if any(p in ('','.','..') or ':' in p or p.endswith((' ','.')) or Path(p).is_reserved() for p in parts):
        raise ValueError('Mod 内文件路径无效 '+rel)
    path=folder
    for p in parts:
        path=path/p
        if path.is_symlink() or path.is_junction():
            raise ValueError('Mod 文件不能使用链接 '+rel)
    if not path.resolve().is_relative_to(folder): raise ValueError('文件超出曲包范围')
    return path

def audio_path(folder,rel):
    path=path_for(folder,rel)
    if path.suffix.lower()!='.ogg' or not path.is_file():
        raise ValueError('找不到 Mod 内的 OGG 分轨 '+rel)
    return path

def stamp(path):
    return {f:digest(path_for(path,f),'sha256') for f in DOCUMENTS if (path/f).exists()}

def motion_id(part):
    m=part.find('Motion')
    if m is None:return '-'
    x=deepcopy(m)
    for e in x.iter():
        e.tail=None
        if not (e.text or '').strip():e.text=None
    return hashlib.sha256(ET.tostring(x)).hexdigest()

def inputs(track,sources):
    return [digest(sources[t]) for t in track['files']]

def signature(track,hashes,quality):
    return (hashes,track['db'],track['offset'],quality,key(track.get('edit')),
            track.get('master',0)-track.get('baseMaster',0))

def instrument(part):
    return part.attrib['instruments'].split(',')[0].strip().lower()

def sheet(track):
    return {k:track[k] for k in EDIT_KEYS if k in track}

def clock(song,previous,rate):
    length=time_value(song['length'],'歌曲时长',.15)
    requested=number(song['bpm'],20,400,'BPM')
    if previous is not None:
        old_bpm=float(previous.get('bpm'))
        old_beats=int(previous.get('beats'))
        duration=old_beats*60/old_bpm
        # Game-compatible OGG granule lengths may differ from the XML clock.
        # Metadata edits must not implicitly pad/re-encode a valid existing Mod.
        if abs(duration-length)<.025:
            if old_bpm==requested:return duration,old_beats,old_bpm
            length=duration
    duration=round(length*rate)/rate
    beats=max(math.ceil(duration/3),min(math.floor(duration*400/60),round(duration*requested/60)))
    return duration,beats,beats*60/duration

def rebase(track):
    # A standalone Mod already has offset, gain and merged stems baked in.
    shift=track['offset']
    for field_name in ('manual','custom','auto'):
        for hit in track[field_name]:hit['t']+=shift
    for interval in track['exclude']:
        interval[0]+=shift
        interval[1]+=shift
    track.pop('edit',None)
    track.update(offset=0,db=0,baseMaster=track['master'])

class Library:
    """Only locally recorded cache entries can recover stems. No external paths in XML."""
    def __init__(self,home):
        self.home=Path(home)
        self.cache=self.home/'Sources'
        self.records=self.home/'Encoded'
        self.backups=self.home/'Backups'

    def known(self,md5):
        return (self.records/(md5+'.json')).is_file()

    def remember(self,path,originals,params,cache):
        md5=digest(path)
        self.records.mkdir(parents=True,exist_ok=True)
        record=self.records/(md5+'.json')
        data=dict(sha256=digest(path,'sha256'),sources=[],params=params)
        if cache:
            self.cache.mkdir(parents=True,exist_ok=True)
            for src in originals:
                sha=digest(src,'sha256')
                filename=sha+src.suffix.lower()
                target=self.cache/filename
                if not target.is_file() or digest(target,'sha256')!=sha:
                    with tempfile.NamedTemporaryFile(dir=self.cache,delete=False) as tmp:
                        with src.open('rb') as f:shutil.copyfileobj(f,tmp)
                    os.replace(tmp.name,target)
                data['sources'].append([filename,src.name])
        if not cache and record.exists():return
        with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=self.records,delete=False) as tmp:
            tmp.write(key(data))
        os.replace(tmp.name,record)

    def recover(self,path,md5,params):
        if not self.known(md5):return []
        try:
            data=load_json((self.records/(md5+'.json')).read_text(encoding='utf8'))
            if data['params']!=params or digest(path,'sha256')!=data['sha256']:return []
            result=[]
            for filename,name in data['sources']:
                if not re.fullmatch(r'[a-f0-9]{64}\.[a-z0-9]+',filename):return []
                src=self.cache/filename
                if not src.is_file() or digest(src,'sha256')!=src.stem:return []
                result.append((src,name))
            return result
        except (KeyError,ValueError,OSError,TypeError):return []

@dataclass
class Original:
    part: ET.Element
    md5: str
    encoded: bool
    signature: tuple
    motion: dict
    scale: float = 1

def motion_state(track):
    mode=track['mode']
    keys=['mode','inst','offset','legacy']
    if mode=='custom':keys+=['custom']
    elif not track.get('legacy'):
        keys+=['auto']
        if mode=='assist':keys+=['manual','exclude']
    return deepcopy({k:track.get(k) for k in keys})

@dataclass
class Pack:
    folder: Path
    root: ET.Element
    manifest: ET.Element
    multiplayer: ET.Element
    stamps: dict
    songs: dict = field(default_factory=dict)
    tracks: dict = field(default_factory=dict)
    backup: str = ''

    def check(self):
        if stamp(self.folder)!=self.stamps:
            raise ValueError('Mod 配置已在外部修改。请重新打开，避免覆盖。')
        for old in self.tracks.values():
            if digest(audio_path(self.folder,old.part.get('file')))!=old.md5:
                raise ValueError('分轨已在外部修改，请重新打开 '+old.part.get('file'))

    @classmethod
    def read(cls,folder,api):
        folder=folder.resolve()
        stamps=stamp(folder)
        root=parse(folder/'BandPack.xml')
        manifest=parse(folder/'filelist.xml')
        multi=parse(folder/'Multiplayer.xml') if 'Multiplayer.xml' in stamps else ET.Element('Items')
        if root.tag!='BandPack' or not root.findall('Songs/Song') or manifest.tag!='contentpackage':
            raise ValueError('请选择 Band Together 附加曲包文件夹或 BandPack.xml')
        pack=cls(folder,root,manifest,multi,stamps)
        node=root.find('Studio')
        if node is not None and node.get('format')!='1':
            raise ValueError('此曲包使用了其他版本的 Studio 数据，请保留原文件。')
        state=load_json(node.text) if node is not None else {}
        slug=re.sub('[^a-z0-9_-]','-',re.sub('(?i)^bandtogether_','',folder.name).lower())[:48] or uid()
        project=dict(title=manifest.get('name',folder.name),id=state.get('id',slug),
                     version=manifest.get('modversion','1.0.0'),quality=state.get('quality','normal'),songs=[])
        notes=[]
        for entry in root.findall('Songs/Song'):
            sid=entry.attrib['song']
            bpm=number(float(entry.attrib['bpm']),20,400,'BPM')
            length=int(entry.attrib['beats'])*60/bpm
            song=dict(id=sid,title=entry.get('title',sid),bpm=bpm,source=entry.get('source',''),
                      range=float(entry.attrib['range']),length=length,tracks=[],
                      master=number(state.get('masters',{}).get(sid,0),-40,12,'总音量'))
            if sid in pack.songs:raise ValueError('重复的歌曲 ID '+sid)
            pack.songs[sid]=entry
            project['songs'].append(song)
            for part in entry.findall('Parts/Part'):
                pid=part.attrib['id']
                inst=instrument(part)
                if inst not in ACTIONS:raise ValueError('暂不支持编辑该乐器 '+inst)
                path=audio_path(folder,part.attrib['file'])
                md5=digest(path)
                edit=state.get('songs',{}).get(sid,{}).get(pid,{})
                if edit and (edit.get('md5')!=md5 or edit.get('motion')!=motion_id(part)
                             or edit.get('inst')!=inst or edit.get('bpm')!=bpm):
                    notes.append(part.get('label',pid)+' 的文件已变化，已优先读取游戏数据')
                    edit={}
                track=dict(id=uid(),label=part.get('label',pid),inst=inst,db=0,offset=0,
                           master=song['master'],baseMaster=song['master'],
                           mute=False,solo=False,sensitivity=50,manual=[],custom=[],exclude=[],mode='auto')
                sources=[(path,path.name)]
                scale=1
                if edit:
                    track.update(sheet(edit))
                    params=edit['params']
                    track.update(db=params['db'],offset=params['offset'],baseMaster=params.get('baseMaster',0))
                    if params.get('edit'):track['edit']=params['edit']
                    if edit.get('encoded'):
                        original=api._library.recover(path,md5,params)
                        if original:
                            sources=original
                            scale=number(params.get('scale',1),0,1,'混音比例')
                        elif track['db'] or track['offset'] or params['count']>1 or track.get('edit') or track['master']!=track['baseMaster']:
                            rebase(track)
                            notes.append(track['label']+' 缺少原始素材，已使用成品 OGG，音量和偏移以成品为准')
                else:
                    m=part.find('Motion')
                    if m is not None:
                        for hit in m.findall('Hit'):
                            k=hit.attrib['target']
                            if k not in ACTIONS[inst] or LANE[k]!=hit.get('limb'):
                                raise ValueError('不支持的动作或肢体 '+k)
                            track['custom'].append(dict(t=float(hit.get('beat'))*60/bpm,k=k,
                                                        s=float(hit.get('strength','1'))))
                        track['mode']='custom'
                    else:track['legacy']=True
                track.update(files=[api._register(p) for p,_ in sources],names=[n for _,n in sources],
                             md5=md5,encoded=bool(edit.get('encoded') or api._library.known(md5)))
                if 'auto' not in track:
                    # The UI computes a preview once. An absent Motion must stay absent.
                    track['scan']=True
                    track['auto']=[]
                song['tracks'].append(track)
                pack.tracks[track['id']]=Original(part,md5,track['encoded'],
                    signature(track,inputs(track,api._sources),project['quality']),motion_state(track),scale)
        return pack,project,notes

def replace_children(parent,tag,elements):
    old=parent.findall(tag)
    index=list(parent).index(old[0]) if old else len(parent)
    for item in old:parent.remove(item)
    for i,item in enumerate(elements):parent.insert(index+i,item)

def manifest_path(node):
    return node.get('file','').replace('\\','/').removeprefix('%ModDir%/').lower()

def copy_tree(src,dst):
    if dst.resolve().is_relative_to(src):raise ValueError('备份目录不能位于曲包内')
    for path in src.rglob('*'):
        rel=path.relative_to(src)
        path_for(src,str(rel))
        if path.is_file():
            target=dst/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,target)
            if digest(path,'sha256')!=digest(target,'sha256'):raise IOError('备份校验失败 '+str(rel))

def install(stage,folder,undo):
    """Commit only staged files, keeping a rollback copy on the same volume."""
    done=[]
    files=sorted((f for f in stage.rglob('*') if f.is_file()),key=lambda f:f.name=='BandPack.xml')
    try:
        for file in files:
            rel=file.relative_to(stage)
            target=path_for(folder,str(rel))
            target.parent.mkdir(parents=True,exist_ok=True)
            before=None
            if target.exists():
                if digest(file,'sha256')==digest(target,'sha256'):continue
                before=undo/rel
                before.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(target,before)
            os.replace(file,target)
            done.append((target,before))
    except BaseException:
        for target,before in reversed(done):
            if before is None:target.unlink()
            else:os.replace(before,target)
        raise

def output_name(s,p,folder,reserved):
    base=f'Music/song-{s:02d}/{p}'
    name=base+'.ogg'
    while name.lower() in reserved or (folder/name).exists():
        name=base+'-'+uid()+'.ogg'
    reserved.add(name.lower())
    return name

class Plan:
    def __init__(self,api,project,old,destination,action,cache):
        self.api=api
        self.project=project
        self.old=old
        self.folder=destination.resolve()
        self.inplace=(old is not None and old.folder==self.folder and action=='save')
        self.action=action
        self.cache=cache
        self.report=[]
        self.warn=[]
        self.jobs=[]
        self.rate,self.quality=PRESETS[project['quality']]
        self.hashes={}
        self.changed=0
        self.reused=0
        slug=project['id']
        if not re.fullmatch('[a-z0-9_-]{1,48}',slug):raise ValueError('曲包 ID 只支持小写英文、数字、下划线和短横线')
        if not re.fullmatch(r'[0-9]{1,4}(\.[0-9]{1,4}){1,3}',project['version']):raise ValueError('版本格式应类似 1.0.0')
        if not project['songs']:raise ValueError('没有歌曲')
        if not self.inplace:
            if self.folder.exists():raise ValueError(f'{self.folder.name} 已存在，请选择其他上级目录或修改曲包 ID')
            if old and self.folder.is_relative_to(old.folder):raise ValueError('另存和发布目录不能在原 Mod 中')
        if old:old.check()
        known={x.md5 for x in old.tracks.values() if x.encoded} if old else set()
        ids=set()
        for song in project['songs']:
            title=name_of(song['title'])
            if not 1<=len(song['tracks'])<=16:raise ValueError(title+' 需要 1–16 个声部')
            previous=old.songs.get(song['id']) if old else None
            duration,beats,bpm=clock(song,previous,self.rate)
            old_length=int(previous.get('beats'))*60/float(previous.get('bpm')) if previous is not None else 0
            jobs=[]
            for tr in song['tracks']:
                tr['master']=number(song.get('master',0),-40,12,'总音量')
                label=name_of(tr['label'])
                if tr['id'] in ids:raise ValueError('重复的声部标识')
                ids.add(tr['id'])
                if tr['inst'] not in ACTIONS or not 1<=len(tr['files'])<=32:raise ValueError('声部配置无效 '+label)
                orig=old.tracks.get(tr['id']) if old else None
                hashes=inputs(tr,api._sources)
                for token,md5 in zip(tr['files'],hashes):
                    if api._fingerprints[token]!=md5:raise ValueError(label+' 的源文件已变化，请重新打开或导入')
                    self.hashes[token]=md5
                sig=signature(tr,hashes,project['quality'])
                encode=not orig or orig.signature!=sig or abs(old_length-duration)>.0001
                if encode:
                    self.changed+=1
                    for pos,(token,md5) in enumerate(zip(tr['files'],hashes)):
                        src=api._sources[token]
                        name=tr['names'][pos] if pos<len(tr.get('names',[])) else src.name
                        tagged=md5 in known or api._library.known(md5)
                        if tagged or src.suffix.lower() in LOSSY:
                            self.warn.append(dict(song=title,track=label,name=name,known=tagged,md5=md5))
                else:self.reused+=1
                jobs.append((tr,orig,sig,encode))
            self.jobs.append((song,previous,duration,beats,bpm,jobs))

    def verify(self):
        if self.old:self.old.check()
        for token,expected in self.hashes.items():
            if digest(self.api._sources[token])!=expected:raise ValueError('操作期间音频已变化，请重新打开工程')
        if not self.inplace and self.folder.exists():raise ValueError('目标目录已存在')

    def commit(self):
        self.verify()
        with tempfile.TemporaryDirectory(prefix='.bt-write-',dir=self.folder.parent) as tmp:
            stage=Path(tmp)/'pack'
            stage.mkdir()
            pack,versions=self.build(stage)
            self.verify()
            if self.inplace:
                if not self.old.backup:
                    where=self.api._library.backups/(time.strftime('%Y%m%d-%H%M%S')+'-'+uid())/self.folder.name
                    copy_tree(self.folder,where)
                    self.old.backup=str(where)
                pack.backup=self.old.backup
                # Keep original audio available for repeated edits in this session.
                for token,md5 in self.hashes.items():
                    src=self.api._sources[token]
                    if src.is_relative_to(self.folder) and (stage/src.relative_to(self.folder)).is_file():
                        saved=self.api._tmp/(uid()+src.suffix)
                        shutil.copy2(src,saved)
                        self.api._sources[token]=saved
                self.old.check()
                install(stage,self.folder,Path(tmp)/'rollback')
            else:
                stage.rename(self.folder)
        pack.stamps=stamp(self.folder)
        result=dict(folder=str(self.folder),path=str(self.folder/'BandPack.xml'),versions=versions,
                    size=sum(f.stat().st_size for f in self.folder.rglob('*') if f.is_file()),
                    report=self.report,backup=pack.backup,encoded=self.changed,reused=self.reused)
        return pack,result

    def build(self,stage):
        project=self.project
        old=self.old
        publish=self.action=='publish'
        if old:
            root,manifest,multi=deepcopy((old.root,old.manifest,old.multiplayer))
            if self.action=='copy':
                for k in list(manifest.attrib):
                    if k.lower()=='steamworkshopid':del manifest.attrib[k]
        else:
            root=ET.Element('BandPack')
            ET.SubElement(root,'Songs')
            manifest=ET.Element('contentpackage',corepackage='False',gameversion='1.15.38.1')
            multi=ET.Element('Items')
        pack=Pack(self.folder,root,manifest,multi,{})
        manifest.set('name',name_of(project['title']))
        manifest.set('modversion',project['version'])
        if multi.get('songPackVersion')!=project['version']:multi.set('songPackVersion',project['version'])
        for node in root.findall('Studio'):root.remove(node)
        state=dict(id=project['id'],quality=project['quality'],songs={},masters={})
        versions={}
        paths=Counter(o.part.get('file').replace('\\','/').lower() for o in old.tracks.values()) if old else Counter()
        reserved=set(paths)
        current={}
        for index,(song,previous,duration,beats,bpm,jobs) in enumerate(self.jobs,1):
            sid=song['id']
            entry=deepcopy(previous) if previous is not None else ET.Element('Song',song=project['id']+'-'+sid)
            if previous is None:ET.SubElement(entry,'Parts')
            game_id=entry.get('song')
            if game_id in state['songs']:raise ValueError('歌曲 ID 重复 '+game_id)
            meta=state['songs'][game_id]={}
            state['masters'][game_id]=song.get('master',0)
            pack.songs[sid]=entry
            if entry.get('title',game_id)!=song['title']:entry.set('title',name_of(song['title']))
            number(song['range'],1,100000,'听音范围')
            for attr,val in [('bpm',bpm),('beats',beats),('range',song['range'])]:
                if not entry.get(attr) or float(entry.get(attr))!=val:entry.set(attr,str(val))
            if song.get('source'):entry.set('source',name_of(song['source']))
            elif entry.get('source'):entry.attrib.pop('source')
            count=round(duration*self.rate)
            # Partial updates keep the mix attenuation of the previous render.
            # A standalone baked stem starts at unity to avoid applying it twice.
            scales={tr['id']:orig.scale if orig else 1 for tr,orig,_,_ in jobs}
            dirty=[tr for tr,_,_,encode in jobs if encode]
            if dirty:
                if len(dirty)==len(jobs):
                    # A new full mix must not inherit the previous limiter reduction.
                    scales={tr['id']:1 for tr in dirty}
                mixed=np.zeros(count,'f')
                maximum=0
                for tr in dirty:
                    x=render(tr,self.api._sources,self.rate,count)*scales[tr['id']]
                    mixed+=x
                    maximum=max(maximum,peak(x))
                factor=min(1,.92/max(maximum,peak(mixed),1e-9))
                if factor<1:
                    for tr in dirty:scales[tr['id']]*=factor
                    self.report.append(f"{song['title']} 新编码声部降低 {-20*math.log10(factor):.1f} dB 防止削波")
                if len(dirty)<len(jobs):
                    from engine import decode
                    mixed*=factor
                    for _,orig,_,encode in jobs:
                        if encode:continue
                        x=decode(audio_path(old.folder,orig.part.get('file')),self.rate)[:count]
                        mixed[:len(x)]+=x
                    if peak(mixed)>1:
                        self.report.append(song['title']+' 合奏峰值超过满幅，请检查音量。其余分轨未重新编码。')
            parts=[]
            occupied={o.part.get('id').lower() for _,o,_,_ in jobs if o}
            for j,(tr,orig,sig,encode) in enumerate(jobs,1):
                inst=tr['inst']
                if orig:
                    part=deepcopy(orig.part)
                    pid=part.get('id')
                    rel=part.get('file').replace('\\','/')
                    if encode and paths[rel.lower()]>1:
                        rel=output_name(index,'part-'+str(j)+'-'+inst,self.folder,reserved)
                        part.set('file',rel)
                    if instrument(part)!=inst:part.set('instruments',inst)
                else:
                    pid='lead-'+inst
                    if pid in occupied:pid=f'part-{j}-{inst}'
                    while pid in occupied:pid='part-'+uid()+'-'+inst
                    occupied.add(pid)
                    rel=output_name(index,pid,self.folder,reserved)
                    part=ET.Element('Part',id=pid,instruments=inst,file=rel)
                if part.get('label',pid)!=tr['label']:part.set('label',tr['label'])
                current[rel.lower()]=rel
                path=path_for(stage,rel)
                scale=scales[tr['id']]
                params=dict(db=tr['db'],offset=tr['offset'],count=len(tr['files']),scale=scale)
                if tr.get('edit'):params['edit']=tr['edit']
                if tr.get('master'):params['master']=tr['master']
                if tr.get('baseMaster'):params['baseMaster']=tr['baseMaster']
                if encode:
                    path.parent.mkdir(parents=True,exist_ok=True)
                    audio=render(tr,self.api._sources,self.rate,count)*scale
                    part.set('active',encode_track(path,audio,self.rate,self.quality,duration))
                    md5=digest(path)
                    self.api._library.remember(path,[self.api._sources[k] for k in tr['files']],params,self.cache)
                    encoded=True
                else:
                    md5,encoded=orig.md5,orig.encoded
                    if not self.inplace:
                        path.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copy2(audio_path(old.folder,rel),path)
                original_motion=orig and orig.motion==motion_state(tr) and float(previous.get('bpm'))==bpm
                if not original_motion and not tr.get('legacy'):
                    old_m=part.find('Motion')
                    if old_m is not None:part.remove(old_m)
                    write_motion(part,tr,duration,bpm)
                    if old_m is not None:
                        m=part.find('Motion')
                        for k,v in old_m.attrib.items():m.attrib.setdefault(k,v)
                        m.extend(child for child in old_m if child.tag!='Hit')
                parts.append(part)
                meta[pid]=dict(**sheet(tr),md5=md5,encoded=encoded,motion=motion_id(part),inst=inst,bpm=bpm,params=params)
                pack.tracks[tr['id']]=Original(part,md5,encoded,sig,motion_state(tr),scale)
                versions[tr['id']]=dict(md5=md5,encoded=encoded)
            replace_children(entry.find('Parts'),'Part',parts)
        replace_children(root.find('Songs'),'Song',list(pack.songs.values()))
        if not publish:
            ET.SubElement(root,'Studio',format='1').text=key(state)
        for e in list(manifest.findall('Other')):
            rel=manifest_path(e)
            if rel in paths and rel not in current:manifest.remove(e)
        for tag,rel in [('Item','Multiplayer.xml'),('Other','BandPack.xml')]+[('Other',r) for r in current.values()]:
            if not any(manifest_path(e)==rel.lower() for e in manifest.findall(tag)):
                ET.SubElement(manifest,tag,file='%ModDir%/'+rel)
        if old and not self.inplace:
            # Include declared resources and workshop artwork, never local caches or backups.
            extras={manifest_path(e) for e in manifest if e.get('file')}
            for f in old.folder.rglob('*'):
                rel=f.relative_to(old.folder)
                name=rel.as_posix().lower()
                if name in current or name in paths or name in ('bandpack.xml','filelist.xml','multiplayer.xml'):continue
                if publish and name not in extras and not (len(rel.parts)==1 and f.suffix.lower() in ('.png','.jpg','.jpeg','.wav')):continue
                if f.is_file():
                    src=path_for(old.folder,str(rel))
                    target=path_for(stage,str(rel))
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(src,target)
        for filename,node,original in zip(DOCUMENTS,(root,manifest,multi),
                            (old.root,old.manifest,old.multiplayer) if old else (None,None,None)):
            if old and filename in old.stamps and ET.tostring(node)==ET.tostring(original):
                if not self.inplace:shutil.copy2(old.folder/filename,stage/filename)
            else:xml(stage/filename,node)
        return pack,versions
