"""Install the optional Windows GPU runtime privately, then run one local worker."""
from pathlib import Path
from ai_diagnostics import tail
import hashlib, http.client, json, os, shutil, subprocess, tempfile, time, threading, urllib.request, urllib.parse, zipfile

ASSETS=Path(__file__).resolve().parent/'ai'
FILES=json.loads((ASSETS/'files.json').read_text(encoding='utf8'))
SIZES=json.loads((ASSETS/'sizes.json').read_text(encoding='utf8'))
VERSION='cuda128-'+hashlib.sha256((ASSETS/'files.json').read_bytes()).hexdigest()[:12]

class Cancelled(Exception): pass

class _RouteInfo(urllib.request.BaseHandler):
    # Observe HTTPS after ProxyHandler (100), before HTTPSHandler (500).
    # Track the redirect target too, never the proxy endpoint or the signed URL.
    handler_order=450

    def __init__(self,job,source):
        self.job=job
        self.source=source

    def https_open(self,req):
        job=self.job
        domain=urllib.parse.urlsplit(req.full_url).hostname or ''
        job.route=self.source if req.has_proxy() or getattr(req,'_tunnel_host',None) else '直连'
        job.route_host=domain
        job.update('连接下载源 · '+job.download_name)
        return None

def open_download(req,*,job,timeout):
    # urlopen caches its first ProxyHandler across the entire installation.
    # A new opener follows current proxy settings without affecting other requests.
    env=urllib.request.getproxies_environment()
    proxies=env or urllib.request.getproxies()
    origin='环境变量代理' if env else 'Windows 系统代理'
    opener=urllib.request.build_opener(urllib.request.ProxyHandler(proxies),_RouteInfo(job,origin))
    return opener.open(req,timeout=timeout)

def checked(path):
    if not path.is_file(): return False
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()==FILES[path.name]['sha256']

class Job:
    def __init__(self,folder):
        self.root=Path(folder).resolve()
        self.runtime=self.root/VERSION
        self.downloads=self.root/'downloads'
        self.stop=threading.Event()
        self.status='正在准备'
        self.percent=-1
        self.failed_output=self.failed_log=self.host=self.download_name=''
        self.received=self.exit_code=0
        self.route=self.route_host=''
        self.attempts=[]
        self.amounts={}
        self.sizes=dict(SIZES)
        self.snapshot=dict(text=self.status,percent=-1,download=None)

    def has_runtime(self):
        return (self.runtime/'ready').is_file() and (self.runtime/'python.exe').is_file()

    def inventory(self):
        # Reuse downloaded bytes and installed packages without contacting a mirror.
        installed=self.has_runtime()
        amounts={}
        for name,size in self.sizes.items():
            dest=self.downloads/name
            part=dest.with_suffix(dest.suffix+'.part')
            if installed and not name.endswith('.ckpt'):
                count=size
            elif dest.is_file() and dest.stat().st_size==size:
                count=size
            else:
                count=part.stat().st_size if part.is_file() else 0
            self.sizes[name]=max(size,count)
            amounts[name]=count
        return amounts

    def remaining(self):
        count=sum(self.inventory().values())
        return max(0,sum(self.sizes.values())-count)

    def transfer(self):
        if not self.amounts:return None
        key=self.download_name
        current=None
        if key in self.amounts:
            self.sizes[key]=max(self.received,self.sizes[key])
            self.amounts[key]=self.received
            label={'python.zip':'Python 运行环境','sw.ckpt':'BS-RoFormer SW · 六轨模型',
                   'drums.ckpt':'DrumSep · 鼓组模型'}.get(key)
            label=label or ('PyTorch · CUDA 12.8' if key.startswith('torch-') else key.split('-')[0])
            current=dict(label=label,received=self.amounts[key],total=self.sizes[key],
                         index=list(self.sizes).index(key)+1,count=len(self.sizes))
        return dict(received=sum(self.amounts.values()),total=sum(self.sizes.values()),current=current,
                    route=self.route if current else '')

    def update(self,text,percent=-1):
        if self.stop.is_set(): raise Cancelled()
        self.status=text
        self.percent=percent
        # Publish one consistent snapshot for the UI polling thread.
        self.snapshot=dict(text=text,percent=percent,download=self.transfer())

    def ready(self):
        return (self.runtime/'python.exe').is_file() and (self.runtime/'ready').is_file() and all(
            (self.downloads/k).is_file() for k in FILES if k.endswith('.ckpt'))

    def _completed(self,dest):
        # Size is for display only. Only a matching digest may reach this point.
        self.received=dest.stat().st_size
        if dest.name in self.amounts:
            self.sizes[dest.name]=self.received
            self.update('已校验 '+dest.name,100)
        self.download_name=''
        return dest

    def _stream(self,response,part,start):
        name=self.download_name
        length=response.headers.get('Content-Length') or ''
        if response.status==206:
            span=response.headers.get('Content-Range','')
            if not span.startswith(f'bytes {start}-'):
                raise ValueError('续传位置错误')
            length=span.partition('/')[2]
        else:
            # A server can ignore Range and return the entire object.
            start=0
        try:
            size=int(length)
            if response.status!=206:size+=start
            if not start<size<=2**53-1:size=0
        except (ValueError,TypeError,OverflowError):size=0
        if name in self.sizes:self.sizes[name]=size or max(start,SIZES[name])
        self.received=start
        self.update('正在下载 '+name)
        with part.open('ab' if start else 'wb') as f:
            while block:=response.read(512*1024):
                f.write(block)
                self.received=f.tell()
                self.update('正在下载 '+name)
        return size

    def fetch(self,name):
        self.download_name=name
        self.route=self.route_host=''
        self.attempts=[]
        self.host=''
        self.received=self.amounts.get(name,0)
        dest=self.downloads/name
        part=dest.with_suffix(dest.suffix+'.part')
        self.update('检查 '+name)
        if checked(dest):return self._completed(dest)
        if part.is_file():
            with part.open('rb') as f:
                complete=hashlib.file_digest(f,'sha256').hexdigest()==FILES[name]['sha256']
            if complete:
                part.replace(dest)
                return self._completed(dest)
        last=''
        for attempt,url in enumerate(FILES[name]['urls']*3):
            if attempt and self.stop.wait(min(2**(attempt-1),3)):raise Cancelled()
            self.route=self.route_host=''
            try:
                start=part.stat().st_size if part.exists() else 0
                if name in self.sizes and not self.amounts:self.amounts=self.inventory()
                self.host=urllib.parse.urlsplit(url).hostname
                self.received=start
                req=urllib.request.Request(url,headers={'Range':f'bytes={start}-'} if start else {})
                self.update('连接下载源 · '+name)
                with open_download(req,job=self,timeout=180 if name.startswith('torch-') else 60) as response:
                    size=self._stream(response,part,start)
                self.update('校验 '+name)
                with part.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
                if digest==FILES[name]['sha256']:
                    part.replace(dest)
                    return self._completed(dest)
                # Keep short responses for a Range retry. Never install a corrupt file.
                if self.received < (size or self.sizes.get(name,0)):
                    raise ValueError('传输中断，已保留下载进度')
                part.unlink()
                raise ValueError('文件校验失败')
            except (OSError,ValueError,http.client.HTTPException) as e:
                if getattr(e,'code',0)==416:part.unlink(missing_ok=True)
                self.received=part.stat().st_size if part.exists() else 0
                last=str(e)
                cause=getattr(e,'reason',e)
                code=getattr(e,'code',None) or getattr(cause,'winerror',None) or getattr(cause,'errno',None)
                self.attempts.append(f"第 {attempt+1} 次 · {self.route_host or self.host} · {self.route or '连接前'} · {type(cause).__name__} {code or ''}")
                self.update('重新连接 · '+name)
        self.update('下载 '+name)
        raise ValueError(f'{name} 下载失败。{last}')

    def command(self,args,log,progress=None):
        tmp=self.root/'temp'
        tmp.mkdir(parents=True,exist_ok=True)
        env=dict(os.environ,TEMP=str(tmp),TMP=str(tmp),CUDA_CACHE_PATH=str(tmp/'cuda'),
                 TORCH_HOME=str(tmp/'torch'),PYTHONUTF8='1',PIP_CONFIG_FILE=os.devnull)
        with log.open('w',encoding='utf8') as fp:
            proc=subprocess.Popen([str(a) for a in args],cwd=tmp,env=env,stdin=subprocess.DEVNULL,
                stdout=fp,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                while proc.poll() is None:
                    if self.stop.wait(.2):raise Cancelled()
                    if progress and progress.is_file():
                        try:
                            phase,pct=json.loads(progress.read_text(encoding='utf8'))
                            self.update({'sw':'分离乐器和人声','drums':'分析鼓件','save':'生成声部' }[phase],pct)
                        except (ValueError,OSError,KeyError):pass
            finally:
                if proc.poll() is None:proc.kill()
                proc.wait()
        if proc.returncode:
            self.failed_log=log.name
            self.failed_output=tail(log)
            self.exit_code=proc.returncode
            detail=self.failed_output.strip().splitlines()
            msg=detail[-1][:240] if detail else str(proc.returncode)
            raise ValueError(msg)

    def install(self):
        self.downloads.mkdir(parents=True,exist_ok=True)
        if not self.ready():self.amounts=self.inventory()
        if not self.has_runtime():
            if shutil.disk_usage(self.root).free<11*1024**3: raise ValueError('请确保 EXE 所在磁盘有至少 11 GiB 可用空间')
            for name in FILES:
                if not name.endswith('.ckpt'):self.fetch(name)
            self.update('正在安装独立 Python 与 PyTorch')
            with tempfile.TemporaryDirectory(dir=self.root,prefix='install-') as folder:
                stage=Path(folder)/'python'
                with zipfile.ZipFile(self.downloads/'python.zip') as z:z.extractall(stage)
                pip=next(k for k in FILES if k.startswith('pip-'))
                with zipfile.ZipFile(self.downloads/pip) as z:z.extractall(stage/'Lib/site-packages')
                (stage/'python312._pth').write_text('python312.zip\n.\nLib/site-packages\nimport site\n',encoding='ascii')
                wheels=[self.downloads/k for k in FILES if k.endswith('.whl') and k!=pip]
                self.command([stage/'python.exe','-I','-B','-m','pip','--isolated','install','--no-deps',
                    '--no-index','--no-cache-dir','--no-compile','--disable-pip-version-check',*wheels],self.root/'install.log')
                self.update('检查 CUDA 运行环境')
                self.command([stage/'python.exe','-I','-B','-c',
                    'import torch, numpy, yaml, scipy.signal, ml_collections, einops, rotary_embedding_torch, beartype, packaging;print(torch.__version__)'],self.root/'check.log')
                (stage/'ready').touch()
                if self.runtime.exists(): self.runtime.rename(self.root/('incomplete-'+str(time.time_ns())))
                stage.rename(self.runtime)
            for name in FILES:
                if not name.endswith('.ckpt'):(self.downloads/name).unlink(missing_ok=True)
        for name in FILES:
            if name.endswith('.ckpt'):self.fetch(name)
        self.amounts={}

    def run(self,source,output,ffmpeg):
        import msvcrt
        self.root.mkdir(parents=True,exist_ok=True)
        with (self.root/'busy.lock').open('a+b') as lock:
            lock.seek(0)
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError: raise ValueError('另一窗口正在使用 AI 分轨，请稍后再试')
            self.install()
            self.update('解码立体声音频')
            output.mkdir(parents=True,exist_ok=True)
            raw=output/'input.pcm'
            try:
                self.command([ffmpeg,'-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',source,
                    '-map','0:a:0','-ac','2','-ar','44100','-f','f32le',raw],self.root/'decode.log')
                if not raw.stat().st_size:raise ValueError('音频为空')
                if shutil.disk_usage(output).free<raw.stat().st_size*6:raise ValueError('分轨输出空间不足')
                self.update('加载模型并检查 NVIDIA 显卡')
                self.command([self.runtime/'python.exe','-I','-B','-X','utf8',ASSETS/'worker.py',
                    self.downloads,output],self.root/'worker.log',output/'progress.json')
            finally:raw.unlink(missing_ok=True)
            self.update('准备导入声部')
            return json.loads((output/'result.json').read_text(encoding='utf8'))

