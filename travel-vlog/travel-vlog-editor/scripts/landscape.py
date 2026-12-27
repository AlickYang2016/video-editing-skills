"""Reframe an approved edit from native sources, preserving its mastered audio.

Input is an explicit local JSON configuration. See references/landscape.md.
No network access, transcription, translation, or automatic editorial changes.
"""
import argparse, datetime, hashlib, json, os, pathlib, re, shutil, subprocess, sys
from PIL import Image, ImageDraw, ImageFont
from layout import wrap, safe_text
from vlog import read, write, run, sha, stamp

REVISION = 'landscape-1'
HEAD = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Base,Arial,46,&H00FFFFFF,&H00FFFFFF,&H00101010,&H70000000,0,0,0,0,100,100,0,0,1,2,1,8,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''

def event(a, b, text, layer=1):
    return f'Dialogue: {layer},{stamp(a)},{stamp(b)},Base,,0,0,0,,{text}'

def probe(c, p):
    return json.loads(run([c['ffprobe'], '-v', 'error', '-show_streams', '-show_format', '-of', 'json', p]).stdout)

def vf(s):
    # Same processing as the approved source treatment; retouch is an explicit
    # per-shot option, never a claim that every face was detected or beautified.
    scale = 'scale=1080:608:flags=lanczos' if s.get('skin_smooth') else 'scale=1920:1080:flags=lanczos'
    f = scale+',setsar=1,fps=30'
    if s.get('skin_smooth'):
        f += ",format=yuv444p,split=3[ba][bb][bc];[bb]bilateral=sigmaS=9:sigmaR=0.08:planes=7[bs];[bc]geq=lum='if(between(cb(X,Y),80,125)*between(cr(X,Y),135,175),255,0)':cb=128:cr=128,format=gray,gblur=sigma=4[bm];[ba][bs][bm]maskedmerge,format=yuv420p"
    f += ',eq=contrast=1.04:saturation=1.10:brightness=0.012,unsharp=5:5:0.3'
    if s.get('skin_smooth'): f += ',scale=1920:1080:flags=lanczos'
    return f+',format=yuv420p'

def ass_filter(w, fonts):
    # FFmpeg runs with cwd=w, so the subtitles path is relative and never needs escaping (apostrophes, colons).
    try: fonts = os.path.relpath(fonts, w)
    except ValueError: pass   # fonts on another drive: keep the absolute path
    fonts = str(fonts).replace('\\', '/').replace(':', '\\:')
    if "'" in fonts: raise ValueError('font_dir must not contain an apostrophe: '+fonts)
    return f"ass=subtitles.ass:fontsdir='{fonts}'"

def evidence_dir(output):
    # One evidence folder per output file, so a new render never overwrites an earlier one's evidence.
    return output.parent/(output.stem+'_检查与字幕')

def qa_gate(v, a, total, lufs, peak, same_audio, unexpected):
    problems=[]
    if [v['width'],v['height']]!=[1920,1080] or v['r_frame_rate']!='30/1': problems.append(f"video is {v['width']}x{v['height']} @ {v['r_frame_rate']}, expected 1920x1080 @ 30/1")
    if abs(float(v['duration'])-total)>=.04: problems.append(f"video duration {float(v['duration']):.3f}s differs from planned {total:.3f}s")
    if abs(float(v['duration'])-float(a['duration']))>.5: problems.append(f"video {float(v['duration']):.3f}s and audio {float(a['duration']):.3f}s durations differ by more than 0.5s")
    if abs(lufs+16)>1: problems.append(f'loudness {lufs} LUFS is outside -16 +/- 1')
    if peak>-1: problems.append(f'true peak {peak} dBFS is above -1')
    if not same_audio: problems.append('output audio is not bit-identical to audio_master')
    if unexpected: problems.append(f'unexpected black intervals: {unexpected}')
    if problems: raise ValueError('Technical QA failed: '+'; '.join(problems))

def rows(c, text, language, size, width):
    f = ImageFont.truetype(c['fonts'][language]['path'], size)
    return wrap(safe_text(text), f, width)


def audit_caption_positions(c, geometry):
    """Check reviewed obstruction intervals, not infer object importance from pixels."""
    regions = c.get('caption_obstructions', [])
    strict = c.get('require_obstruction_for_top', False)
    elevated, changes, warnings = [], 0, []
    previous = None
    for g in geometry:
        pos = g['position']
        if previous is not None and pos != previous: changes += 1
        previous = pos
        reasons = [r for r in regions if g['start'] < r['end'] and r['start'] < g['end']]
        if pos != 'bottom':
            if strict and not reasons:
                raise ValueError('Upper caption without a reviewed obstruction interval')
            if strict and any(not r.get('reason') for r in reasons):
                raise ValueError('Obstruction needs a review reason')
            covered = sorted((max(g['start'],r['start']),min(g['end'],r['end'])) for r in reasons)
            end = g['start']
            for a,b in covered:
                if strict and a > end + .75: raise ValueError('Upper caption persists outside obstruction')
                end = max(end,b)
            if strict and g['end'] > end + .75: raise ValueError('Upper caption returns too late')
            elevated.append(dict(start=g['start'],end=g['end'],reasons=[r.get('reason') for r in reasons]))
        if not 0 <= g['top'] < g['bottom'] <= 1080: raise ValueError('Caption outside frame')
    total=sum(g['end']-g['start'] for g in geometry)
    upper=sum(g['end']-g['start'] for g in elevated)
    for g in elevated:
        if g['end']-g['start'] > 10: warnings.append(dict(kind='long_upper_cue',**g))
    return dict(status='PASS',method='Reviewed obstruction intervals + geometry and timing checks; not automatic semantic vision',
                caption_count=len(geometry),upper_cues=len(elevated),upper_seconds=round(upper,3),
                bottom_display_percent=round(100*(1-upper/total),2) if total else 100,
                position_changes=changes,elevated=elevated,warnings=warnings)

def compile_ass(c, w):
    caps, labels, facts = c['captions'], c['labels'], c['facts']
    events, geometry = [], []
    for q in caps:
        placement=q.get('position','bottom')
        if placement not in ('bottom','top','top_left'): raise ValueError('Unknown caption placement')
        active = any(q['start'] < x['end'] and x['start'] < q['end'] for x in labels)
        width, x = (850,480) if placement=='top_left' else ((900,1390) if active and placement=='bottom' else (1730,960))
        if placement=='top' and any(q['start']<f['end'] and f['start']<q['end'] for f in facts):
            raise ValueError('Top caption intersects a fact card; use reviewed top_left placement')
        blocks = []
        style=c.get('caption_style',{})
        gap=style.get('language_gap',8)
        for lang, size, step in [('zh', style.get('zh_size',68), style.get('zh_step',80)), ('en', style.get('en_size',50), style.get('en_step',62))]:
            for text in rows(c, q[lang], lang, size, width):
                blocks.append((lang, size, step, text))
        height = sum(x[2] for x in blocks)+gap
        y = 70 if placement.startswith('top') else style.get('bottom',1036)-height
        if height>301: raise ValueError('Caption too tall: '+q['zh'])
        geometry.append(dict(start=q['start'], end=q['end'], x=x, top=y, bottom=y+height, width=width, rows=len(blocks),position=placement))
        last = None
        for lang, size, step, text in blocks:
            if last and last != lang: y += gap
            fam = c['fonts'][lang]['family']
            events.append(event(q['start'], q['end'], f'{{\\an8\\pos({x},{y})\\fn{fam}\\fs{size}\\b{int(lang=="zh")}\\bord2.4\\shad1}}{text}'))
            y += step; last = lang
    for q in labels:
        for lang, size, y in [('label_en', 64, 865), ('label_zh', 50, 960)]:
            txt = safe_text(q['en' if lang=='label_en' else 'zh'])
            f = ImageFont.truetype(c['fonts'][lang]['path'], size)
            if f.getlength(txt)>825: raise ValueError('Place label too wide: '+txt)
            fam=c['fonts'][lang]['family']
            base=f'\\an7\\pos(64,{y})\\fad(250,300)\\fn{fam}\\fs{size}\\b1'
            events.append(event(q['start'],q['end'],f'{{{base}\\bord7\\blur5\\3c&H3C28EB&\\1a&HFF&\\shad0}}{txt}',3))
            events.append(event(q['start'],q['end'],f'{{{base}\\bord1.5\\3c&H1E1478&\\shad2}}{txt}',4))
    for q in facts:
        lines=[]
        for lang,size in [('zh',40),('en',34)]:
            lines += [(lang,size,t) for t in rows(c,q[lang],lang,size,790)]
        h=sum(sz+10 for _,sz,_ in lines)+32
        if h>c.get('fact_max_height',240): raise ValueError('Fact card too tall: '+q['zh'])
        x,y,ww,rr=1000,54,860,22
        # A rounded dark glass panel, preserving enough image outside it.
        shape=f'm {x+rr} {y} l {x+ww-rr} {y} b {x+ww} {y} {x+ww} {y} {x+ww} {y+rr} l {x+ww} {y+h-rr} b {x+ww} {y+h} {x+ww} {y+h} {x+ww-rr} {y+h} l {x+rr} {y+h} b {x} {y+h} {x} {y+h} {x} {y+h-rr} l {x} {y+rr} b {x} {y} {x} {y} {x+rr} {y}'
        events.append(event(q['start'],q['end'],f'{{\\an7\\pos(0,0)\\bord0\\shad0\\c&H4A4036&\\alpha&H55&\\p1}}{shape}{{\\p0}}',5))
        events.append(event(q['start'],q['end'],f'{{\\an7\\pos(0,0)\\bord0\\shad0\\p1}}m 1018 {y+22} l 1023 {y+22} l 1023 {y+h-22} l 1018 {y+h-22}{{\\p0}}',6))
        yy=y+16
        for lang,size,txt in lines:
            fam=c['fonts'][lang]['family']
            events.append(event(q['start'],q['end'],f'{{\\an7\\pos(1044,{yy})\\fn{fam}\\fs{size}\\b0\\bord0.7}}{txt}',6)); yy+=size+10
    def title(a,b,lines):
        for text,size,y,lang in lines:
            events.append(event(a,b,f'{{\\an8\\pos(960,{y})\\fad(350,400)\\fn{c["fonts"][lang]["family"]}\\fs{size}\\b1\\bord2}}{safe_text(text)}',7))
    title(.35,4.45,[(c['title_en'],64,740,'label_en'),(c['title_zh'],54,830,'label_zh'),(c['region'],38,916,'en')])
    ending=sum(s['frames'] for s in c['segments'])/30
    title(ending,ending+4,[(c['title_en'],64,380,'label_en'),(c['title_zh'],54,480,'label_zh'),(c['region'],40,570,'en'),('本集完 · END',34,680,'zh')])
    (w/'subtitles.ass').write_text(HEAD+'\n'.join(events)+'\n',encoding='utf-8-sig')
    write(w/'caption_geometry.json',geometry)
    write(w/'caption_position_audit.json',audit_caption_positions(c,geometry))
    write(w/'captions.json',[{k:q[k] for k in ('start','end','zh','en','position') if k in q} for q in caps])
    for lang in ('zh','en','bilingual'):
        text='\n\n'.join(f'{i+1}\n{stamp(q["start"],True)} --> {stamp(q["end"],True)}\n'+('\n'.join(q[l] for l in ('zh','en')) if lang=='bilingual' else q[lang]) for i,q in enumerate(caps))
        (w/f'FULL_{lang}.srt').write_text(text+'\n',encoding='utf-8-sig')
    return ending+4

def encoder(c):
    return ['-c:v','h264_nvenc','-preset','p4','-cq','19','-profile:v','high'] if c.get('encoder')=='h264_nvenc' else ['-c:v','libx264','-preset','fast','-crf','19']

def status(c, phase, **kw):
    monitor_status='failed' if phase=='FAILED' else 'completed' if phase.startswith('TECHNICAL_PASS') else 'running'
    d=dict(name=c.get('name','Landscape review export')+' / '+phase,pid=os.getpid(),status=monitor_status,phase=phase,updated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),**kw)
    write(pathlib.Path(c['progress_meta']),d)
    if c.get('state_file'):
        p=pathlib.Path(c['state_file']); state=read(p)
        state.setdefault('full_landscape_revision',{}).update(d,status=phase,output=c['output'],work_directory=c['work_dir'])
        write(p,state)

def previews(c,w,total):
    dst=w/'previews';dst.mkdir(exist_ok=True)
    for n,t in enumerate(c['preview_times']):
        s=next((s for s in c['segments'] if s['timeline']<=t<s['timeline']+s['frames']/30),None)
        if not s: continue
        graph=f'[0:v]{vf(s)},setpts=PTS-STARTPTS+{t}/TB,{ass_filter(w,c["font_dir"])},setpts=PTS-STARTPTS[v]'
        fp=w/'preview_filter.txt';fp.write_text(graph,encoding='utf8')
        run([c['ffmpeg'],'-v','error','-y','-threads','2','-ss',s['start']+t-s['timeline'],'-i',pathlib.Path(s['source']).resolve(),'-filter_complex_threads','2','-/filter_complex',fp,'-map','[v]','-frames:v','1',dst/f'{n:02d}_{t:.2f}.jpg'],cwd=w)
    return dst

def audio_hash(c,p):
    return run([c['ffmpeg'],'-v','error','-i',p,'-map','0:a:0','-c','copy','-f','hash','-hash','sha256','-']).stdout.strip()

def render(c,w,total):
    output=pathlib.Path(c['output'])
    if output.exists(): raise FileExistsError('Refusing to overwrite '+str(output))
    cache=w/'cache';cache.mkdir(exist_ok=True);files=[]
    started=datetime.datetime.now(datetime.timezone.utc).isoformat()
    # optional progress notifier (slack_board.py); does nothing unless you provide one
    try: import slack_board
    except ImportError: slack_board = type("slack_board", (), {"start": staticmethod(lambda *a, **k: type("NoBoard", (), {"__getattr__": lambda s, n: (lambda *a, **k: None)})())})   # slack_board.py was not copied along: render without a board
    board=slack_board.start(output.stem,[('seg','分段编码',None),('mix','最终合成',None)])
    for i,s in enumerate(c['segments']):
        src=pathlib.Path(s['source']);st=src.stat()
        key=hashlib.sha256(json.dumps([REVISION,str(src),st.st_size,st.st_mtime_ns,s['start'],s['frames'],vf(s),encoder(c)]).encode()).hexdigest()[:20]
        out=cache/(key+'.mp4'); receipt=out.with_suffix('.json')
        if not (out.exists() and receipt.exists() and read(receipt).get('sha256')==sha(out)):
            status(c,'BUILDING_SEGMENTS',completed_units=i,total_units=len(c['segments']),started_at=started,current_segment=i+1)
            tmp=out.with_suffix('.part.mp4');fp=w/'segment_filter.txt';fp.write_text(f'[0:v]{vf(s)}[v]',encoding='utf8')
            run([c['ffmpeg'],'-v','error','-y','-threads','2','-ss',s['start'],'-t',s['frames']/30,'-i',src,'-filter_complex_threads','2','-/filter_complex',fp,'-map','[v]','-an','-frames:v',s['frames'],*encoder(c),'-pix_fmt','yuv420p',tmp])
            run([c['ffmpeg'],'-v','error','-xerror','-threads','2','-i',tmp,'-f','null','-'])
            v=next(x for x in probe(c,tmp)['streams'] if x['codec_type']=='video')
            if int(v['nb_frames'])!=s['frames']: raise ValueError(f'Source frame count mismatch at segment {i}')
            tmp.replace(out);write(receipt,dict(sha256=sha(out),frames=s['frames']))
        files.append(out)
        print(f'SEGMENT {i+1}/{len(c["segments"])}',flush=True);board.step('seg',i+1,len(c['segments']))
    end=w/'ending.mp4'
    run([c['ffmpeg'],'-v','error','-y','-f','lavfi','-i','color=c=0x0c1013:s=1920x1080:r=30:d=4','-an','-frames:v','120',*encoder(c),end]);files.append(end)
    concat=w/'concat.txt';concat.write_text('\n'.join("file '"+str(p).replace('\\','/').replace("'","'\\''")+"'" for p in files),encoding='utf8')
    body=w/'body.mp4';run([c['ffmpeg'],'-v','error','-y','-f','concat','-safe','0','-i',concat,'-c','copy',body])
    progress=w/'export.progress'
    status(c,'COMPOSING',duration_seconds=total,progress_file=str(progress),started_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
    pending=w/'FULL.pending.mp4';fp=w/'compose_filter.txt'
    board.follow('mix',str(progress),float(total))
    fp.write_text(f'[0:v]{ass_filter(w,c["font_dir"])},fade=t=in:d=0.6,fade=t=out:st={total-1}:d=1[v]',encoding='utf8')
    run([c['ffmpeg'],'-v','error','-y','-threads','2','-i',body,'-i',pathlib.Path(c['audio_master']).resolve(),'-filter_complex_threads','2','-/filter_complex',fp,'-map','[v]','-map','1:a:0',*encoder(c),'-pix_fmt','yuv420p','-c:a','copy','-map_metadata','-1','-movflags','+faststart','-progress',progress,pending],cwd=w)
    status(c,'VALIDATING',eta=None)
    log=run([c['ffmpeg'],'-hide_banner','-nostats','-xerror','-threads','2','-i',pending,'-vf','blackdetect=d=0.4:pix_th=0.08','-af','ebur128=peak=true','-f','null','-']).stderr
    (w/'technical_qa.log').write_text(log,encoding='utf8')
    lufs=float(re.findall(r'I:\s*(-?[\d.]+) LUFS',log)[-1]);peak=float(re.findall(r'Peak:\s*(-?[\d.]+) dBFS',log)[-1])
    p=probe(c,pending);v=next(s for s in p['streams'] if s['codec_type']=='video');a=next(s for s in p['streams'] if s['codec_type']=='audio')
    black=[dict(start=float(x),end=float(y),duration=float(z)) for x,y,z in re.findall(r'black_start:([\d.]+) black_end:([\d.]+) black_duration:([\d.]+)',log)]
    unexpected=[b for b in black if b['start']>1 and b['end']<total-4.3]
    same_audio=audio_hash(c,pending)==audio_hash(c,c['audio_master'])
    qa_gate(v,a,total,lufs,peak,same_audio,unexpected)
    # Legacy readers use full_human_listening. Neither listening route is certified here.
    qa=dict(status='TECHNICAL_PASS_VISUAL_REVIEW_REQUIRED',duration=float(v['duration']),audio_duration=float(a['duration']),size=[1920,1080],fps='30/1',decode='PASS',lufs=lufs,true_peak_dbtp=peak,audio_master_bitstream_identical=same_audio,caption_languages=['zh','en'],caption_count=len(c['captions']),source_intervals=c.get('edit_description','Unchanged; frame counts matched approved caches'),black_intervals=black,unexpected_black=unexpected,full_human_listening='NOT_CERTIFIED',speech_review='NOT_CERTIFIED',word_sync_0_3s='NOT_CERTIFIED',every_frame_privacy_and_faces='NOT_CERTIFIED',native_editor='N/A: FFmpeg review export',sha256=sha(pending))
    write(w/'qa.json',qa)
    output.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(pending,output)
    if sha(output)!=qa['sha256']: raise RuntimeError('Delivery hash mismatch: '+str(output))
    evidence=evidence_dir(output);evidence.mkdir(exist_ok=True)
    for f in [w/'qa.json',w/'subtitles.ass',w/'captions.json',w/'caption_geometry.json',*w.glob('*.srt')]:shutil.copy2(f,evidence/f.name)
    shots=w/'shot_review';shots.mkdir(exist_ok=True)
    times=[1.5,total-2]+[s['timeline']+min(4,s['frames']/60) for s in c['segments']]
    for i,t in enumerate(times):
        run([c['ffmpeg'],'-v','error','-y','-threads','2','-ss',t,'-i',output,'-frames:v','1','-vf','scale=480:270',shots/f'{i:02d}_{t:.2f}.jpg'])
    images=sorted(shots.glob('*.jpg'))
    for off in range(0,len(images),12):
        im=Image.new('RGB',(1920,900),'#111');d=ImageDraw.Draw(im)
        for k,p in enumerate(images[off:off+12]):
            x,y=(k%4)*480,(k//4)*300;im.paste(Image.open(p),(x,y));d.text((x+8,y+273),p.stem,fill='white')
        im.save(w/f'contact_{off//12}.jpg',quality=92)
    status(c,'TECHNICAL_PASS_VISUAL_REVIEW_REQUIRED',output=str(output),qa=str(w/'qa.json'),duration_seconds=total)
    board.ok()
    print('TECHNICAL_PASS',output,flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('config',type=pathlib.Path);ap.add_argument('--preview',action='store_true');args=ap.parse_args()
    sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8')
    c=read(args.config);w=pathlib.Path(c['work_dir']).resolve();w.mkdir(parents=True,exist_ok=True)
    if os.name=='nt':
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    total=compile_ass(c,w)
    try:
        if args.preview: previews(c,w,total)
        else: render(c,w,total)
    except Exception as e:
        status(c,'FAILED',error=str(e));raise
    finally:
        if os.name=='nt':ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)

if __name__=='__main__': main()
