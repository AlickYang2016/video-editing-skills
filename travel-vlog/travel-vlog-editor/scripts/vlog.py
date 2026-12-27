"""Configurable local renderer. No network, automatic translation or publication."""
import argparse, datetime, hashlib, json, os, pathlib, subprocess, sys
from PIL import ImageFont
from layout import header, caption_rows, wrap, font, safe_text
from check_timing import cap as caption_cap, spoken

REVISION = '1.0'
# Editorial metadata (craft.md) that does not change the rendered pixels: kept out of the cache identity.
CRAFT_KEYS = ('timeline','purpose','angle','scene','rating','reason','cutaway','content_reason','audio_lead','xfade')
def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    temp.replace(path)

def run(args, cwd=None):
    result = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, encoding='utf8', errors='replace')
    if result.returncode:
        raise RuntimeError(result.stderr[-4000:])
    return result

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for part in iter(lambda: stream.read(8*1024*1024), b''):
            h.update(part)
    return h.hexdigest()

def stamp(t, srt=False):
    ticks = round(t*(1000 if srt else 100))
    scale = 1000 if srt else 100
    seconds, fraction = divmod(ticks, scale)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}'+(f',{fraction:03d}' if srt else f'.{fraction:02d}')

def init(root):
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError('Initialize into an empty project directory')
    fonts = pathlib.Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'
    cfg = dict(source_dir='media', work_dir='work', output_dir='output', version='review-01',
               ffmpeg='ffmpeg', ffprobe='ffprobe', encoder='libx264', music=None, fps=30,
               canvas=[1080,1440], video_rect=[0,190,1080,608], caption_rect=[54,835,972,470],
               region='REGION / DESTINATION', languages=['zh','en','fr','ja'],
               sizes=dict(zh=50,en=42,fr=42,ja=42), line_height=55, language_gap=14,
               header=dict(region_size=25,region_pos=[64,30],en_size=60,en_pos=[60,72],zh_size=34,zh_pos=[64,140]),
               fonts={k:dict(path=str(fonts/p),family=f) for k,p,f in
                      [('zh','msyhbd.ttc','Microsoft YaHei'),('en','arial.ttf','Arial'),
                       ('fr','arial.ttf','Arial'),('ja','YuGothR.ttc','Yu Gothic'),
                       ('label_en','georgiab.ttf','Georgia')]})
    write(root/'config.json',cfg)
    write(root/'plan.json',dict(logline='One sentence the episode answers.',shots=[dict(source='example.mp4',start=0,end=4,mode='talk',purpose='talk',scene='S01',label_en='MUSEUM',label_zh='博物馆')]))
    write(root/'captions.json',[dict(source='example.mp4',start=.5,end=3.5,zh='一架飞机',en='An aircraft.',fr='Un avion.',ja='飛行機です。')])
    write(root/'facts.json',[])

def resolve(root, value):
    p = pathlib.Path(value)
    return (p if p.is_absolute() else root/p).resolve()

def load(root):
    cfg = read(root/'config.json')
    if not cfg['version'] or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for c in cfg['version']):
        raise ValueError('Version must be a simple new identifier')
    for k in ('source_dir','work_dir','output_dir'):
        cfg[k] = resolve(root,cfg[k])
    for f in cfg['fonts'].values():
        f['path'] = str(resolve(root,f['path']))
        ImageFont.truetype(f['path'],20)
    if cfg.get('music'):
        cfg['music'] = resolve(root,cfg['music'])
    w,h = cfg['canvas']
    vx,vy,vw,vh = cfg['video_rect'];cx,cy,cw,ch = cfg['caption_rect']
    if not (w%2==h%2==0 and 0<=vx<vx+vw<=w and 0<=vy<vy+vh<=h and 0<=cx<cx+cw<=w and vy+vh<=cy<cy+ch<=h):
        raise ValueError('Video and caption regions must fit, be separate, and use even canvas dimensions')
    if cfg['encoder'] not in ('libx264','h264_nvenc'):
        raise ValueError('Unsupported encoder; verify an additional encoder before adding it')
    if len(set(cfg['languages'])) != len(cfg['languages']):
        raise ValueError('Duplicate subtitle language')
    return cfg

def source(cfg, name):
    path = resolve(cfg['source_dir'],name)
    if not path.is_relative_to(cfg['source_dir']) or not path.is_file():
        raise ValueError('Missing source or source path outside source_dir: '+name)
    return path

def probe(cfg,path):
    return json.loads(run([cfg['ffprobe'],'-v','error','-show_streams','-show_format','-of','json',path]).stdout)

def shots(plan):
    # plan.json is either a list of shots or {"logline": ..., "shots": [...]} (storytelling.md).
    if isinstance(plan,dict):plan=plan.get('shots')
    if not isinstance(plan,list):raise ValueError('plan.json must be a list of shots or {"logline": ..., "shots": [...]}')
    return plan

def compile_project(root,cfg):
    plan,caps = shots(read(root/'plan.json')),read(root/'captions.json')
    work = cfg['work_dir']/cfg['version'];work.mkdir(parents=True,exist_ok=True)
    timeline,cues,position = [],[],0.0
    for shot in plan:
        source(cfg,shot['source'])
        if not 0<=shot['start']<shot['end'] or shot['mode'] not in ('talk','ambient','mute'):
            raise ValueError('Invalid source interval or audio mode')
        length = round((shot['end']-shot['start'])*cfg['fps'])/cfg['fps']
        if length<=0:raise ValueError('Segment is shorter than a frame')
        timeline.append(dict(shot,timeline=position,duration=length))
        if shot['mode']=='talk':
            for cue in caps:
                if cue['source']!=shot['source']:continue
                if not 0<=cue['start']<cue['end']:raise ValueError('Invalid caption timing')
                # SUB-02 (cutting.md): a talk line never stays longer than its cap; the excess goes from the front
                a,b=max(shot['start'],cue['start'],cue['end']-caption_cap(spoken(cue,cfg['languages']))),min(shot['end'],cue['end'])
                if b>a:
                    c=dict(cue,start=position+a-shot['start'],end=position+b-shot['start'])
                    caption_rows(cfg,c);cues.append(c)
        position += length
    if not timeline:raise ValueError('Empty plan')
    cues.sort(key=lambda c:c['start'])
    for a,b in zip(cues,cues[1:]):
        if a['end']>b['start']+1e-6:raise ValueError('Overlapping cues require editorial repair')
    w,h=cfg['canvas']
    text=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Arial,42,&H00FFFFFF,&H00FFFFFF,&H0013100C,&H6013100C,0,0,0,0,100,100,0,0,1,1,0,8,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    def event(a,b,body,layer=1):
        return f'Dialogue: {layer},{stamp(a)},{stamp(b)},Caption,,0,0,0,,{body}\n'
    for cue in cues:
        for lang,line,size,x,y in caption_rows(cfg,cue):
            family=cfg['fonts'][lang]['family']
            text+=event(cue['start'],cue['end'],f'{{\\an8\\pos({x},{y:.1f})\\fn{family}\\fs{size}}}{line}')
    facts=read(root/'facts.json') if (root/'facts.json').exists() else []
    for shot in timeline:
        for fact in facts:
            if fact['source']!=shot['source'] or shot['mode']=='mute':continue
            a,b=max(shot['start'],fact['start']),min(shot['end'],fact['end'])
            if b<=a:continue
            if not fact.get('sources'):raise ValueError('Fact card has no source provenance')
            a,b=shot['timeline']+a-shot['start'],shot['timeline']+b-shot['start']
            top=cfg['video_rect'][1]
            text+=event(a,b,f'{{\\an7\\pos(0,0)\\bord0\\1c&H13100C&\\p1}}m 0 0 l {w} 0 l {w} {top} l 0 {top}{{\\p0}}',4)
            y=18
            for lang,size in [('zh',cfg['header']['zh_size']),('en',cfg['header']['zh_size']-2)]:
                for line in wrap(safe_text(fact[lang]),font(cfg,lang,size),w-100):
                    if y+size+12>top:raise ValueError('Fact card overflows its header region')
                    family=cfg['fonts'][lang]['family']
                    text+=event(a,b,f'{{\\an8\\pos({w/2},{y})\\fn{family}\\fs{size}}}{line}',5);y+=size+10
    (work/'captions.ass').write_text(text,encoding='utf-8-sig')
    write(work/'timeline.json',timeline);write(work/'captions.json',cues)
    for lang in cfg['languages']:
        (work/(lang+'.srt')).write_text('\n\n'.join(f'{i+1}\n{stamp(c["start"],True)} --> {stamp(c["end"],True)}\n{c[lang]}' for i,c in enumerate(cues)),encoding='utf-8-sig')
    return work,timeline,position

def encoding(cfg):
    return ['-c:v','libx264','-preset','fast','-crf','20'] if cfg['encoder']=='libx264' else ['-c:v','h264_nvenc','-preset','p4','-cq','20']

def decode(cfg,path):
    run([cfg['ffmpeg'],'-v','error','-xerror','-threads','2','-i',path,'-f','null','-'])

def alive(pid):
    if pid<=0:return False
    if os.name=='nt':   # os.kill(pid,0) would terminate the process on Windows
        import ctypes
        k=ctypes.windll.kernel32;h=k.OpenProcess(0x1000,False,pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:return ctypes.GetLastError()==5   # access denied: exists but belongs to another user
        code=ctypes.c_ulong();ok=k.GetExitCodeProcess(h,ctypes.byref(code));k.CloseHandle(h)
        return not ok or code.value==259   # STILL_ACTIVE
    try:os.kill(pid,0)
    except ProcessLookupError:return False
    except PermissionError:return True
    return True

def take_lock(lock):
    # The lock holds the PID of the render that created it; a lock left by a killed render is taken over.
    for attempt in range(2):
        try:
            with lock.open('x') as stream:stream.write(str(os.getpid()))
            return
        except FileExistsError:
            try:pid=int(lock.read_text().strip() or 0)
            except (OSError,ValueError):pid=0
            if attempt or alive(pid):
                raise RuntimeError(f'Segment is being rendered by another process (PID {pid}); wait for it to finish, or delete {lock} if no render is running') from None
            lock.unlink(missing_ok=True)

def cached_segment(cfg,shot):
    path=source(cfg,shot['source']);info=probe(cfg,path)
    video=next(s for s in info['streams'] if s['codec_type']=='video')
    duration=float(video.get('duration',info['format']['duration']))
    if shot['end']>duration+.001:raise ValueError('Planned interval exceeds source endpoint: '+shot['source'])
    if not any(s['codec_type']=='audio' for s in info['streams']):
        raise ValueError('Source has no audio stream; add an explicit silent local derivative or adapt the pipeline')
    img=header(cfg,shot)
    fingerprint=dict(revision=REVISION,source=str(path),size=path.stat().st_size,mtime=path.stat().st_mtime_ns,
                     shot={k:v for k,v in shot.items() if k not in CRAFT_KEYS},canvas=cfg['canvas'],video_rect=cfg['video_rect'],fps=cfg['fps'],encoder=cfg['encoder'],
                     header=hashlib.sha256(img.tobytes()).hexdigest())
    cache=cfg['work_dir']/'cache';cache.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256(json.dumps(fingerprint,sort_keys=True).encode()).hexdigest()[:24]
    output=cache/(key+'.mkv');marker=cache/(key+'.json')
    if output.exists() and marker.exists() and read(marker).get('sha256')==sha(output):return output
    lock=cache/(key+'.lock')
    take_lock(lock)
    try:
        layer=cache/(key+'.png');img.save(layer)
        x,y,vw,vh=cfg['video_rect'];w,h=cfg['canvas'];vol={'talk':1,'ambient':.25,'mute':0}[shot['mode']]
        fc=f'[0:v]scale={vw}:{vh}:force_original_aspect_ratio=decrease,pad={vw}:{vh}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={cfg["fps"]},pad={w}:{h}:{x}:{y}:color=0x0c1013[v];[v][1:v]overlay=shortest=1,format=yuv420p[out]'
        part=cache/(key+'.part.mkv')
        run([cfg['ffmpeg'],'-v','error','-y','-threads','2','-ss',shot['start'],'-t',shot['duration'],'-i',path,'-loop','1','-i',layer,
             '-filter_complex_threads','2','-filter_complex',fc,'-map','[out]','-map','0:a:0','-af',f'aresample=48000,volume={vol},apad,atrim=0:{shot["duration"]}',
             '-t',shot['duration'],*encoding(cfg),'-pix_fmt','yuv420p','-c:a','pcm_s16le','-ac','2','-ar','48000',part])
        decode(cfg,part);part.replace(output);write(marker,dict(sha256=sha(output),fingerprint=fingerprint))
        return output
    finally:lock.unlink(missing_ok=True)

def audit(cfg,path,total):
    import re
    decode(cfg,path);p=probe(cfg,path)
    vd=float(next(s for s in p['streams'] if s['codec_type']=='video')['duration'])
    ad=float(next(s for s in p['streams'] if s['codec_type']=='audio')['duration'])
    log=run([cfg['ffmpeg'],'-hide_banner','-nostats','-i',path,'-vn','-af','ebur128=peak=true','-f','null','-']).stderr
    loud=float(re.findall(r'I:\s*(-?[\d.]+) LUFS',log)[-1]);peak=float(re.findall(r'Peak:\s*(-?[\d.]+) dBFS',log)[-1])
    x,y,w,h=cfg['video_rect']
    log=run([cfg['ffmpeg'],'-hide_banner','-nostats','-threads','2','-i',path,'-vf',f'crop={w}:{h}:{x}:{y},blackdetect=d=0.4:pix_th=0.08','-an','-f','null','-']).stderr
    black=[dict(start=float(a),end=float(b),duration=float(c)) for a,b,c in re.findall(r'black_start:([\d.]+) black_end:([\d.]+) black_duration:([\d.]+)',log)]
    passed=abs(vd-ad)<=.5 and abs(vd-total)<=.5 and abs(loud+16)<=1 and peak<=-1 and not black
    return dict(status='TECHNICAL_PASS_REVIEW_REQUIRED' if passed else 'FAILED_REQUIRES_REVIEW',decode='PASS',duration=vd,av_difference=abs(vd-ad),
                planned_duration=total,lufs=loud,true_peak=peak,black_intervals=black,
                not_certified=['Full listening (Astra or human)','Every word within 0.3s','Every-frame privacy and face treatment','Native editor round-trip'])

def render(root,cfg):
    work,timeline,total=compile_project(root,cfg)
    destination=cfg['output_dir']/cfg['version']
    if destination.exists():raise ValueError('Output version already exists; choose a new version')
    def state(phase,**kw):write(root/'state.json',dict(version=cfg['version'],phase=phase,updated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),**kw))
    try:
        # optional progress notifier (slack_board.py); does nothing unless you provide one
        try: import slack_board
        except ImportError: slack_board = type("slack_board", (), {"start": staticmethod(lambda *a, **k: type("NoBoard", (), {"__getattr__": lambda s, n: (lambda *a, **k: None)})())})   # slack_board.py was not copied along: render without a board
        board=slack_board.start(f"{root.name}｜{cfg['version']}",[('seg','分段缓存',None),('mix','最终合成',None)])
        state('CACHE',completed=0,total=len(timeline));files=[]
        for n,shot in enumerate(timeline,1):
            files.append(cached_segment(cfg,shot));state('CACHE',completed=n,total=len(timeline));board.step('seg',n,len(timeline))
        # Numeric aliases avoid concat-file escaping problems in user directory names.
        for n,f in enumerate(files):
            alias=work/f'clip-{n:04d}.mkv'
            if alias.exists() and sha(alias)!=sha(f):raise ValueError('Stale work alias: choose a new version after editing the plan')
            if not alias.exists():
                import shutil
                try:os.link(f,alias)
                except OSError:shutil.copy2(f,alias)
        (work/'concat.txt').write_text('\n'.join(f"file 'clip-{n:04d}.mkv'" for n in range(len(files))),encoding='utf8')
        body=work/'body.mkv';run([cfg['ffmpeg'],'-v','error','-y','-f','concat','-safe','0','-i',work/'concat.txt','-c','copy',body])
        # Run from work so filter syntax never embeds an absolute user path.
        fc="[0:v]ass=filename=captions.ass[v];[0:a]highpass=f=80,afftdn=nr=8:nf=-40,acompressor=threshold=0.08:ratio=3:attack=8:release=180[a];"
        args=[cfg['ffmpeg'],'-v','error','-y','-threads','2','-i',body]
        if cfg.get('music'):
            args+=['-stream_loop','-1','-i',cfg['music']]
            expr='+'.join(f'between(t,{s["timeline"]},{s["timeline"]+s["duration"]})' for s in timeline if s['mode']=='talk') or '0'
            fc+=f"[1:a]atrim=0:{total},volume='if(gt({expr},0),0.035,0.12)':eval=frame,afade=t=out:st={max(0,total-2)}:d=2[m];[a][m]amix=inputs=2:normalize=0[mix];[mix]loudnorm=I=-16:TP=-2:LRA=11[aout]"
        else:fc+='[a]loudnorm=I=-16:TP=-2:LRA=11[aout]'
        (work/'filters.txt').write_text(fc,encoding='utf8')
        part=work/'review.pending.mp4';progress=work/'render.progress'
        state('RENDER',duration_seconds=total,progress_file=str(progress),eta=None)
        board.follow('mix',str(progress),float(total))
        cmd=args+['-filter_complex_threads','2','-filter_complex_script','filters.txt','-map','[v]','-map','[aout]','-t',total,*encoding(cfg),'-pix_fmt','yuv420p','-c:a','aac','-b:a','256k','-movflags','+faststart','-progress',progress,part]
        proc=subprocess.run([str(x) for x in cmd],cwd=work,capture_output=True,text=True,encoding='utf8',errors='replace')
        if proc.returncode:raise RuntimeError(proc.stderr[-4000:])
        state('TECHNICAL_QA',eta=None);qa=audit(cfg,part,total);write(work/'qa.json',qa)
        if qa['status']!='TECHNICAL_PASS_REVIEW_REQUIRED':raise ValueError('Technical QA failed; see work/qa.json')
        import shutil
        destination.mkdir(parents=True)
        out=destination/'review.mp4';shutil.copy2(part,out)
        if sha(part)!=sha(out):raise RuntimeError('Delivery hash mismatch')
        for f in [work/'captions.ass',work/'captions.json',work/'timeline.json',work/'qa.json',*work.glob('*.srt')]:shutil.copy2(f,destination/f.name)
        frames=destination/'review-frames';frames.mkdir()
        for n,t in enumerate([min(.5,total/2),max(0,total-.5)]+[s['timeline']+s['duration']/2 for s in timeline]):
            run([cfg['ffmpeg'],'-v','error','-y','-threads','2','-ss',t,'-i',out,'-frames:v','1','-vf','scale=360:-2',frames/f'{n:03d}.jpg'])
        write(destination/'manifest.json',dict(output=out.name,sha256=sha(out),bytes=out.stat().st_size))
        state('AWAITING_VISUAL_REVIEW',output=str(out),qa=str(destination/'qa.json'))
        board.ok();print(out)
    except Exception as exc:
        state('FAILED',error=str(exc));raise

def main():
    sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser();p.add_argument('action',choices=['init','compile','render']);p.add_argument('project',type=pathlib.Path)
    a=p.parse_args();root=a.project.resolve()
    if a.action=='init':init(root);return
    cfg=load(root)
    if a.action=='compile':print(compile_project(root,cfg)[0])
    else:render(root,cfg)

if __name__=='__main__':main()
