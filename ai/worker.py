"""Studio's sole separation pipeline. Input is interleaved 44.1 kHz stereo float."""
from pathlib import Path
import json, sys, gc
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import numpy as np
import torch, yaml
from scipy.io import wavfile
from scipy.signal import resample_poly, find_peaks
from ml_collections import ConfigDict
from models.bs_roformer.bs_roformer import BSRoformer
from models.mdx23c_tfc_tdf_v3 import TFC_TDF_net

RATE=44100
def progress(phase,pct):
    (out/'progress.json').write_text(json.dumps([phase,pct]),encoding='utf8')

def load(key):
    path=HERE/'models'/(key+'.yaml')
    cfg=yaml.safe_load(path.read_text(encoding='utf8').replace('!!python/tuple',''))
    params=cfg['model']
    if key=='sw':
        for k in ['freqs_per_bands','multi_stft_resolutions_window_sizes']:
            params[k]=tuple(params[k])
        model=BSRoformer(**params)
    else:
        model=TFC_TDF_net(ConfigDict(cfg))
    data=torch.load(weights/(key+'.ckpt'),map_location='cpu',weights_only=True)
    model.load_state_dict(data.get('state_dict',data),strict=True)
    return model.eval().cuda(),cfg['training']['instruments'],cfg['audio']['chunk_size']

@torch.inference_mode()
def separate(key,x):
    gc.collect()
    torch.cuda.empty_cache()
    progress(key,0)
    model,names,chunk=load(key)
    hop=chunk//4
    pad=chunk-hop
    n=x.shape[-1]
    padded=np.pad(x,((0,0),(pad,pad+chunk)),mode='reflect')
    window=np.hanning(chunk).astype('f')
    # Keep the complete drum bus. Only kick and snare drive the enhanced motion.
    keep=names if key=='sw' else ['kick','snare']
    indices=[names.index(k) for k in keep]
    result=np.zeros((len(keep),2,n),'f')
    count=np.zeros(n,'f')
    steps=range(0,n+pad,hop)
    last=-1
    for i,j in enumerate(steps):
        a=torch.from_numpy(padded[:,j:j+chunk].copy()).unsqueeze(0).cuda()
        b=model(a)[0].float().cpu().numpy().reshape(len(names),2,chunk)
        left=max(j-pad,0)
        right=min(n,j-pad+chunk)
        section=slice(left-j+pad,right-j+pad)
        result[:,:,left:right]+=b[indices,:,section]*window[section]
        count[left:right]+=window[section]
        pct=(i+1)*100//len(steps)
        if pct!=last:progress(key,pct);last=pct
    result/=count
    if not np.isfinite(result).all():raise ValueError('分轨结果异常')
    return dict(zip(keep,result))

def hits(samples,kind):
    x=resample_poly(samples.mean(axis=0),80,147)
    frames=np.lib.stride_tricks.sliding_window_view(np.pad(x,480),960)[::240]
    window=np.hanning(960).astype('f')
    pieces=[]
    for j in range(0,len(frames)-2,512):
        spec=np.abs(np.fft.rfft(frames[j:j+514]*window))
        pieces.append(np.maximum(0,spec[2:]-spec[:-2]).sum(axis=1))
    if not pieces:return []
    flux=np.concatenate(pieces)
    scale=max(float(np.percentile(flux,99.5)),.15*float(flux.max()),1e-6)
    return [dict(t=round(float(i+2)/100,3),k=kind,s=round(float(np.clip(flux[i]/scale,.18,1)),3))
            for i in find_peaks(flux,prominence=scale*.18,distance=7)[0]]

def main():
    torch.set_num_threads(4)
    if not torch.cuda.is_available():raise RuntimeError('请检查 NVIDIA 显卡和驱动，CUDA 不可用')
    x=np.fromfile(out/'input.pcm',dtype='<f4').reshape(-1,2).T
    peak=np.abs(x).max()
    if not np.isfinite(peak) or peak<1e-7:raise ValueError('未读到有效声音')
    gain=.88/peak
    x*=gain
    stems=separate('sw',x)
    levels={k:round(10*float(np.log10(max(1e-14,float(np.mean(v*v)/np.mean(x*x))))),1) for k,v in stems.items()}
    motion=[]
    if levels['drums']>-60:
        kit=separate('drums',stems['drums'])
        for k,v in kit.items():
            if np.mean(v*v)>np.mean(x*x)*1e-6:motion.extend(hits(v,k))
    progress('save',100)
    for k,v in stems.items():
        wavfile.write(out/(k+'.wav'),RATE,(v.T/gain).astype('f'))
    (out/'result.json').write_text(json.dumps(dict(levels=levels,motion=motion)),encoding='utf8')

if __name__=='__main__':
    weights,out=map(Path,sys.argv[1:])
    main()
