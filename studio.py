from pathlib import Path
import json, os, secrets, sys, tempfile, threading, mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import numpy as np
import ai_runtime, ai_diagnostics, imageio_ffmpeg
import webview
from webview.dom import DOMEventHandler
from engine import analyse, active, mix_sources, export, midi_hits, ACTIONS, LANE, peak
from packio import Library, Pack, Plan, digest

ROOT=Path(__file__).resolve().parent
HOME=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
GAME=next((d for d in [HOME,*HOME.parents,Path.cwd()] if (d/"Barotrauma.dll").exists()),None)
EXT={".wav",".ogg",".flac",".mp3",".m4a",".aac",".opus",".aif",".aiff"}
NAMES={"btsticks":"鼓组","btkeys":"键盘","btmic":"主唱","btbass":"贝斯","guitar":"吉他","harmonica":"口琴","accordion":"手风琴",
       "btviolin":"小提琴","btsax":"萨克斯"}
ALIASES={"btviolin":"violin fiddle 小提琴","btsax":"sax 萨克斯 萨克森 薩克斯 薩克森",
         "btsticks":"drum sticks kit 鼓","btkeys":"keys piano synth 键 琴键 钢琴",
         "btmic":"mic vocals vocal voice vox 人声 主唱 和声","btbass":"bass 贝斯",
         "guitar":"guitar 吉他","harmonica":"harmonica 口琴","accordion":"accordion 手风琴"}
def guess(stem):
    stem=stem.casefold()
    for inst,values in ALIASES.items():
        if any(v in stem for v in values.split()): return inst
    return "guitar"

def serve(files):
    key=secrets.token_hex(24)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            prefix="/"+key+"/"
            route=urlsplit(self.path).path
            if not route.startswith(prefix): return self.send_error(404)
            name=route[len(prefix):] or "index.html"
            if name in files:
                path=files[name]
            else:
                root=ROOT/"dist"
                path=(root/name).resolve()
                if not path.is_relative_to(root) or not path.is_file(): return self.send_error(404)
            mime={".js":"text/javascript",".css":"text/css",".pcm":"application/octet-stream"}.get(path.suffix,mimetypes.guess_type(path.name)[0])
            try:
                data=path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type",mime or "application/octet-stream")
                self.send_header("Content-Length",str(len(data)))
                self.send_header("Cache-Control","no-store")
                self.send_header("Referrer-Policy","no-referrer")
                self.end_headers()
                self.wfile.write(data)
            except (ConnectionError,OSError): pass
    http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    return http,f"http://127.0.0.1:{http.server_port}/{key}/"

class Studio:
    def __init__(self,tmp,library=None):
        self._tmp=Path(tmp)
        self._files={}
        self._sources={}
        self._drop={}
        self._library=Library(library or self._tmp/'Library')
        self._packs={}
        self._fingerprints={}
        self._pending={}
        self._save_lock=threading.Lock()
        self._dirty=False
        self._window=None
        self._ai_root=HOME/'BandTogetherStudio-AI'
        self._ai_lock=threading.Lock()
        self._ai=None
        self._ai_selected=None
        self._ai_source=None
        self._ai_hits={}
        self._ai_session=None
        self._demo=[]
        # Keep the original duet available in the standalone build without the game.
        assets=ROOT/("dist" if getattr(sys,'frozen',False) else "public")
        self._files["duet.png"]=assets/"duet.png"
        self._duet=[assets/f"harbour-lights-{name}.ogg" for name in ("violin","sax")]
        if GAME:
            mod=GAME/"LocalMods/BandTogether"
            for name,src in [("misc.png",GAME/"Content/Items/Misc/Misc.png"),("tour.png",mod/"UI/Tour.png")]:
                if src.exists(): self._files[name]=src
            for inst in ["btbass","btmic","btsticks","btkeys"]:
                path=mod/f"Music/night-watch-{inst}.ogg"
                if path.exists(): self._demo.append(path)

    def info(self):
        return dict(names=NAMES,actions=ACTIONS,lane=LANE,assets=list(self._files),demo=bool(self._demo),game=bool(GAME))

    def dirty(self,state): self._dirty=bool(state)

    def _dialog(self,mode,**kw):
        paths=self._window.create_file_dialog(mode,**kw)
        if isinstance(paths,str): paths=[paths]
        return [Path(p) for p in paths or []]

    def _register(self,path):
        path=Path(path).resolve()
        if path.suffix.lower() not in EXT or not path.is_file(): raise ValueError(f"找不到支持的分轨文件 {path}")
        token=secrets.token_hex(12)
        self._sources[token]=path
        self._fingerprints[token]=digest(path)
        return token

    def pick(self,kind="audio"):
        if kind=="demo": paths=self._demo
        elif kind=="duet": paths=self._duet
        elif kind in self._drop: paths=self._drop.pop(kind)
        else: paths=self._dialog(webview.FileDialog.OPEN,allow_multiple=True,
                                  file_types=("音频 (*.wav;*.ogg;*.flac;*.mp3;*.m4a;*.aac;*.opus;*.aif;*.aiff)",))
        return [dict(token=self._register(p),name=p.name,inst=guess(p.stem)) for p in paths]

    def ai_explain(self,stage,detail):
        job=ai_runtime.Job(self._ai_root)
        job.status='选择歌曲' if stage=='select' else '导入 AI 分轨'
        return ai_diagnostics.failure(job,str(detail)[:6000],self._ai_source)

    def ai_select(self):
        if self._ai_lock.locked(): raise ValueError("正在分轨")
        paths=self._dialog(webview.FileDialog.OPEN,allow_multiple=False,
            file_types=("音频 (*.wav;*.ogg;*.flac;*.mp3;*.m4a;*.aac;*.opus;*.aif;*.aiff)",))
        if not paths:return None
        src=paths[0].resolve()
        if src.suffix.lower() not in EXT or not src.is_file():raise ValueError("请选择音频文件")
        token=secrets.token_hex(16)
        self._ai_source=src
        self._ai_selected=(token,src)
        job=ai_runtime.Job(self._ai_root)
        return dict(token=token,title=src.stem,name=src.name,folder=str(self._ai_root),
                    installed=job.ready(),remaining=job.remaining())

    def ai_progress(self):
        job=self._ai
        return job.snapshot if job else None

    def ai_cancel(self):
        if self._ai:self._ai.stop.set()

    def ai_run(self,token):
        if not self._ai_lock.acquire(blocking=False):raise ValueError("正在分轨")
        try:
            if not self._ai_selected or self._ai_selected[0]!=token:raise ValueError("请重新选择音频")
            _,src=self._ai_selected
            self._ai_selected=None
            job=ai_runtime.Job(self._ai_root)
            self._ai=job
            if self._ai_session is None:
                scratch=self._ai_root/'temp'
                scratch.mkdir(parents=True,exist_ok=True)
                self._ai_session=tempfile.TemporaryDirectory(dir=scratch,prefix='session-')
            out=Path(self._ai_session.name)/('stems-'+token)
            result=job.run(src,out,imageio_ffmpeg.get_ffmpeg_exe())
            items=[]
            for name,inst in [('vocals','btmic'),('guitar','guitar'),('bass','btbass'),
                              ('drums','btsticks'),('piano','btkeys'),('other','btkeys')]:
                level=result['levels'][name]
                key=self._register(out/(name+'.wav'))
                if name=='drums':self._ai_hits[key]=result['motion']
                label={'piano':'钢琴','other':'其他伴奏'}.get(name,NAMES[inst])
                items.append(dict(token=key,inst=inst,name=name+'.wav',label=label,level=level,
                                  enabled=level>=-55))
            return items
        except ai_runtime.Cancelled:return []
        except Exception as exc:
            if self._ai is None:raise
            return ai_diagnostics.failure(self._ai,exc,src)
        finally:
            self._ai=None
            self._ai_lock.release()

    def _on_drop(self,e):
        paths=[Path(f["pywebviewFullPath"]) for f in e["dataTransfer"]["files"] if f.get("pywebviewFullPath")]
        if paths:
            token=secrets.token_hex(12)
            self._drop[token]=paths
            mod=len(paths)==1 and (paths[0].is_dir() or paths[0].suffix.lower() in ('.xml','.json'))
            self._window.evaluate_js(f'window.dropped("{token}",{json.dumps(mod)})')

    def prepare(self,tokens,inst,sensitivity,scan=True,edit=None):
        y=mix_sources(tokens,self._sources,24000,edit)
        name=secrets.token_hex(12)+".pcm"
        file=self._tmp/name
        y.astype("<f4").tofile(file)
        self._files[name]=file
        peaks=np.max(np.abs(np.pad(y,(0,-len(y)%120))).reshape(-1,120),axis=1)
        result=dict(url=name,seconds=len(y)/24000,peak=peak(y),active=active(y,24000),
                    wave=np.minimum(peaks*255,255).astype("uint8").tolist())
        if scan: result.update(analyse(y,inst,sensitivity))
        if scan and inst=='btsticks' and len(tokens)==1 and not edit and tokens[0] in self._ai_hits:
            enhanced=self._ai_hits[tokens[0]]
            kinds={h['k'] for h in enhanced}
            if kinds:
                # Keep Studio timing for the other kit pieces and resolve limb collisions.
                times={lane:sorted(h['t'] for h in enhanced if LANE[h['k']]==lane)
                       for lane in ('foot','left','right')}
                import bisect
                hits=list(enhanced)
                for hit in result['auto']:
                    if hit['k'] in kinds:continue
                    lane=times[LANE[hit['k']]]
                    i=bisect.bisect_left(lane,hit['t']-.05)
                    if i==len(lane) or lane[i]>=hit['t']+.05:hits.append(hit)
                result['enhanced']=sorted(hits,key=lambda h:h['t'])
        return result

    def midi(self):
        paths=self._dialog(webview.FileDialog.OPEN,file_types=("鼓轨 MIDI (*.mid;*.midi)",))
        return midi_hits(paths[0]) if paths else None

    def load(self,kind="file"):
        if kind in self._drop:
            paths=self._drop.pop(kind)
        elif kind=="folder":
            paths=self._dialog(webview.FileDialog.FOLDER,directory=str(GAME/"LocalMods") if GAME else "")
        else:
            paths=self._dialog(webview.FileDialog.OPEN,directory=str(GAME/"LocalMods") if GAME else "",
                               file_types=("曲包或旧工程 (*.xml;*.json)",))
        if not paths:return
        path=Path(paths[0]).resolve()
        if path.is_file() and path.suffix.lower()=='.json':
            project=json.loads(path.read_text(encoding="utf-8-sig"))
            if project.get("format")!=1 or not project.get("songs"): raise ValueError("无效的 Studio 工程")
            for song in project["songs"]:
                for tr in song["tracks"]:
                    if tr["inst"] not in ACTIONS:raise ValueError("未知乐器")
                    tr["files"]=[self._register(p) for p in tr["files"]]
            return dict(project=project,handle="",path=str(path),notes=["已导入旧工程，首次保存将新建 Mod"])
        if path.is_file() and path.name.lower() not in ("bandpack.xml","filelist.xml"):
            raise ValueError("请选择 BandPack.xml 或 filelist.xml")
        folder=path if path.is_dir() else path.parent
        pack,project,notes=Pack.read(folder,self)
        handle=secrets.token_hex(12)
        self._packs[handle]=pack
        return dict(project=project,handle=handle,path=str(folder/"BandPack.xml"),notes=notes)

    def plan(self,project,handle,action,cache=True):
        with self._save_lock:
            self._pending.clear()
            if action not in ("save","copy","publish"):raise ValueError("保存方式无效")
            old=self._packs[handle] if handle else None
            if old and action=="save":folder=old.folder
            else:
                paths=self._dialog(webview.FileDialog.FOLDER,directory=str(GAME/"LocalMods") if GAME else "")
                if not paths:return
                folder=Path(paths[0])/("BandTogether_"+project["id"])
            plan=Plan(self,project,old,folder,action,cache)
            token=secrets.token_hex(12)
            self._pending[token]=plan
            return dict(token=token,folder=str(folder),warnings=plan.warn,encoded=plan.changed,reused=plan.reused)

    def commit(self,token,confirmed=False):
        with self._save_lock:
            plan=self._pending.pop(token)
            if plan.warn and confirmed is not True:raise ValueError("已取消有损音频转码")
            pack,result=plan.commit()
            if plan.action!="publish":
                handle=secrets.token_hex(12)
                self._packs={handle:pack}
                result["handle"]=handle
            return result

    def cancel(self,token):
        with self._save_lock:self._pending.pop(token,None)

def main():
    check_ai="--self-test-ai" in sys.argv
    check_mod="--self-test-mygo" in sys.argv
    check=check_ai or check_mod or "--self-test" in sys.argv
    passed=threading.Event()
    with tempfile.TemporaryDirectory(prefix="BandStudio-") as temp:
        api=Studio(temp,None if check else Path(os.getenv("LOCALAPPDATA",Path.home()))/"BandTogetherStudio")
        server,url=serve(api._files)
        win=webview.create_window("Band Together Studio · 乐队制曲室",url,js_api=api,
                                  width=1440,height=920,min_size=(1060,680),background_color="#0C131C",hidden=check)
        api._window=win
        def loaded():
            # Ctrl+wheel belongs to the timeline, never to the WebView page.
            from System import Action
            def disable_page_zoom():
                win.native.webview.CoreWebView2.Settings.IsZoomControlEnabled=False
            win.native.Invoke(Action(disable_page_zoom))
            win.dom.document.on("drop",DOMEventHandler(api._on_drop,prevent_default=True))
            if check:
                import time
                for _ in range(100):
                    if win.evaluate_js("!!document.querySelector('.empty .flex button:last-child')"): break
                    time.sleep(.1)
                if check_ai:
                    # Same public UI and worker as normal use, replacing only the native chooser.
                    sample=Path(sys.argv[sys.argv.index('--self-test-ai')+1]).resolve()
                    if not ai_runtime.Job(api._ai_root).ready() or not sample.is_file():
                        win.destroy()
                        return
                    api._dialog=lambda *a,**kw:[sample]
                    win.run_js("document.querySelector('.ai-button').click()")
                    for selector in ('.ai-dialog:not(:has(.stem-list)) .primary','.ai-dialog:has(.stem-list) .primary'):
                        for _ in range(1200):
                            if win.evaluate_js(f'!!document.querySelector("{selector}")'):
                                win.run_js(f'document.querySelector("{selector}").click()')
                                break
                            if win.evaluate_js("!!document.querySelector('.error')"):break
                            time.sleep(.1)
                    for _ in range(300):
                        if win.evaluate_js("document.querySelectorAll('.track .wave').length > 0 && !document.querySelector('.veil')"):
                            passed.set()
                            break
                        if win.evaluate_js("!!document.querySelector('.error')"):break
                        time.sleep(.1)
                elif check_mod and GAME:
                    import shutil
                    source=GAME/'LocalMods/BandTogether_MyGO'
                    folder=Path(shutil.copytree(source,Path(temp)/source.name))
                    api._drop['check']=[folder]
                    win.run_js("window.dropped('check',true)")
                    for _ in range(200):
                        if win.evaluate_js("document.querySelectorAll('.track .wave').length === 4 && !document.querySelector('.veil')"):
                            win.run_js("document.querySelectorAll('header button')[2].click()")
                            break
                        time.sleep(.1)
                    for _ in range(150):
                        if '<Studio ' in (folder/'BandPack.xml').read_text(encoding='utf8') and win.evaluate_js("!document.querySelector('.veil')"):
                            if all(digest(path)==digest(source/'Music'/path.name) for path in (folder/'Music').glob('*.ogg')):
                                passed.set()
                            break
                        time.sleep(.1)
                elif api._demo:
                    win.run_js("document.querySelector('.empty .flex button:last-child').click()")
                    for _ in range(160):
                        if win.evaluate_js("document.querySelectorAll('.track .wave').length === 4 && !document.querySelector('.veil')"):
                            win.run_js("""
                                const line=document.querySelector('.ruler .line')
                                line.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,deltaY:-120,clientX:380,bubbles:true,cancelable:true}))
                                line.dispatchEvent(new PointerEvent('pointerdown',{button:0,clientX:380,bubbles:true}))
                                window.dispatchEvent(new PointerEvent('pointerup'))
                                line.dispatchEvent(new KeyboardEvent('keydown',{code:'KeyS',bubbles:true}))
                            """)
                            break
                        time.sleep(.1)
                    for _ in range(120):
                        if win.evaluate_js("document.querySelectorAll('.track .wave').length === 5 && document.querySelector('.zoom').textContent==='1.25×' && !document.querySelector('.veil')"):
                            passed.set()
                            break
                        time.sleep(.1)
                else:
                    win.run_js("document.querySelector('.empty .flex button:last-child').click()")
                    for _ in range(160):
                        if win.evaluate_js("""document.querySelectorAll('.track .wave').length === 2 &&
                            document.querySelector('.stageTop input').value === 'Harbour Lights' &&
                            document.querySelector('option[value="btviolin"]') &&
                            document.querySelector('option[value="btsax"]') && !document.querySelector('.veil')"""):
                            passed.set()
                            break
                        if win.evaluate_js("!!document.querySelector('.error')"):break
                        time.sleep(.1)
                win.destroy()
        def closing():
            if api._ai_lock.locked():
                api.ai_cancel()
                return False
            if check: return True
            if api._dirty: return win.create_confirmation_dialog("工程未保存","放弃未保存的修改并退出？")
        win.events.loaded+=loaded
        win.events.closing+=closing
        if check:
            watchdog=threading.Timer(280 if check_ai else 55,lambda:os._exit(3))
            watchdog.daemon=True
            watchdog.start()
        try: webview.start(gui="edgechromium",private_mode=True,icon=str(ROOT/"dist/BandTogetherStudio.ico"))
        finally:
            server.shutdown()
            if api._ai_session:api._ai_session.cleanup()
        if check: sys.exit(0 if passed.is_set() else 2)
if __name__=="__main__": main()
