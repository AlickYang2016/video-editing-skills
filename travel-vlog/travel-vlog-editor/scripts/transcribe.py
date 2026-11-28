"""Checkpointed, no-prompt ASR for selected sources; optional faster-whisper dependency."""
import argparse, hashlib, json, pathlib, subprocess
from vlog import load, read, source, write

def main():
    p=argparse.ArgumentParser();p.add_argument('project',type=pathlib.Path);p.add_argument('--model',required=True)
    p.add_argument('--device',choices=['cpu','cuda'],default='cpu');p.add_argument('--language',default='zh');p.add_argument('--vad',action='store_true',help='AUD-03: off by default (VAD drops sentences and hallucinates); pass to enable')
    a=p.parse_args();root=a.project.resolve();cfg=load(root)
    import numpy as np
    from faster_whisper import WhisperModel
    directory=cfg['work_dir']/'transcription';directory.mkdir(parents=True,exist_ok=True)
    names=sorted({s['source'] for s in read(root/'plan.json')})
    model=WhisperModel(a.model,device=a.device,compute_type='int8' if a.device=='cpu' else 'float16',cpu_threads=3)
    for n,name in enumerate(names,1):
        path=source(cfg,name)
        identity=dict(source=str(path),size=path.stat().st_size,mtime=path.stat().st_mtime_ns,model=a.model,language=a.language,vad=a.vad)
        key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:24];output=directory/(key+'.json')
        if not output.exists():
            pcm=subprocess.run([cfg['ffmpeg'],'-v','error','-threads','2','-i',str(path),'-vn','-ac','1','-ar','16000','-f','s16le','-'],capture_output=True,check=True).stdout
            segments,_=model.transcribe(np.frombuffer(pcm,np.int16).astype(np.float32)/32768,language=a.language,beam_size=5,
                                      word_timestamps=True,vad_filter=a.vad,condition_on_previous_text=False,hallucination_silence_threshold=2)
            write(output,dict(identity=identity,segments=[dict(start=s.start,end=s.end,text=s.text,
                words=[dict(start=w.start,end=w.end,text=w.word) for w in s.words]) for s in segments]))
        write(directory/'progress.json',dict(completed=n,total=len(names),latest=name,status='complete' if n==len(names) else 'running'))
        print(f'{n}/{len(names)}',flush=True)
if __name__=='__main__':main()
