"""Synthetic integration test. Output stays outside the repository. No playback."""
import argparse,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'travel-vlog-editor'/'scripts'))
from vlog import init,read,write,load,render

p=argparse.ArgumentParser();p.add_argument('project',type=pathlib.Path);p.add_argument('--ffmpeg',default='ffmpeg');p.add_argument('--ffprobe',default='ffprobe')
a=p.parse_args();root=a.project.resolve()
if root.is_relative_to(ROOT):raise ValueError('Place test artifacts outside the source repository')
init(root);(root/'media').mkdir();cfg=read(root/'config.json');cfg.update(ffmpeg=a.ffmpeg,ffprobe=a.ffprobe)
write(root/'config.json',cfg)
subprocess.run([a.ffmpeg,'-v','error','-f','lavfi','-i','testsrc2=size=640x360:rate=30:duration=4',
                '-f','lavfi','-i','sine=frequency=440:duration=4','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(root/'media'/'example.mp4')],check=True)
render(root,load(root))
q=read(root/'output'/'review-01'/'qa.json');assert q['status']=='TECHNICAL_PASS_REVIEW_REQUIRED'
for lang in ['zh','en','fr','ja']:assert (root/'output'/'review-01'/(lang+'.srt')).is_file()
# Same source interval at a new timeline offset must reuse the existing cache.
before=set((root/'work'/'cache').glob('*.mkv'));cfg['version']='review-02';write(root/'config.json',cfg)
plan=read(root/'plan.json');plan=dict(plan,shots=plan['shots']*2) if isinstance(plan,dict) else plan+plan;write(root/'plan.json',plan)   # init now writes {"logline", "shots"}
render(root,load(root));after=set((root/'work'/'cache').glob('*.mkv'));assert before==after
print('PASS: decode, geometry, four subtitles, loudness, duration, two versions and timeline-independent cache reuse')
