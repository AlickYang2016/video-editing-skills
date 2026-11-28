"""Danmaku density curve of a published Bilibili video, for post-publication review.

Reads a danmaku XML file saved while watching the video in a browser and reports where
viewers comment most and least. It makes no network requests. Bilibili serves only a
recent sample of the pool for large videos, so the curve shows relative attention.
"""
import argparse, json, pathlib, sys, xml.etree.ElementTree as ET

def parse(xml):
    """[(seconds, text)] sorted by time; ignores malformed entries."""
    points=[]
    for d in ET.fromstring(xml).iter('d'):
        try:points.append((float(d.get('p','').split(',')[0]),d.text or ''))
        except ValueError:pass
    return sorted(points)

def curve(points,duration,bucket):
    counts=[0]*max(1,-(-int(duration)//bucket))
    for t,_ in points:counts[min(len(counts)-1,max(0,int(t//bucket)))]+=1
    return counts

def clock(s):return f'{int(s)//60}:{int(s)%60:02d}'

def spark(counts):
    top=max(counts) or 1;return ''.join(' ▁▂▃▄▅▆▇█'[round(c/top*8)] for c in counts)

def peaks(counts,n):return sorted(range(len(counts)),key=lambda i:-counts[i])[:n]

def quiet(counts,bucket,n,skip=60):
    """Quietest buckets after the opening (the first minute always peaks)."""
    start=min(len(counts)-1,skip//bucket);return sorted(range(start,len(counts)),key=lambda i:counts[i])[:n]

def report(points,duration,bucket,n=5,samples=8):
    counts=curve(points,duration,bucket)
    def sample(i):return [t for s,t in points if i*bucket<=s<(i+1)*bucket][:samples]
    return dict(total=len(points),bucket=bucket,counts=counts,spark=spark(counts),
                peaks=[dict(at=clock(i*bucket),count=counts[i],samples=sample(i)) for i in peaks(counts,n)],
                quiet=[dict(at=clock(i*bucket),count=counts[i]) for i in sorted(quiet(counts,bucket,n))])

def png(counts,bucket,path):
    from PIL import Image, ImageDraw
    w,h,pad=1200,360,40;img=Image.new('RGB',(w,h),'white');g=ImageDraw.Draw(img);top=max(counts) or 1
    bw=(w-2*pad)/len(counts)
    for i,c in enumerate(counts):
        y=h-pad-(h-2*pad)*c/top;g.rectangle([pad+i*bw,y,pad+(i+1)*bw-1,h-pad],fill=(66,133,180))
    step=max(1,len(counts)//12)
    for i in range(0,len(counts),step):g.text((pad+i*bw,h-pad+6),clock(i*bucket),fill='black')
    img.save(path)

def main():
    sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser();p.add_argument('xml',type=pathlib.Path,help='saved danmaku XML')
    p.add_argument('--duration',type=float,required=True,help='video length in seconds')
    p.add_argument('--title',default='')
    p.add_argument('--bucket',type=int,help='bucket seconds (default: duration/30, at least 10)')
    p.add_argument('--top',type=int,default=5);p.add_argument('--out',type=pathlib.Path,help='write JSON report')
    p.add_argument('--png',type=pathlib.Path,help='write a bar chart (needs Pillow)')
    a=p.parse_args();meta=dict(title=a.title or a.xml.stem,source=str(a.xml),duration=a.duration);xml=a.xml.read_bytes()
    bucket=a.bucket or max(10,round(meta['duration']/30))
    result=dict(meta,**report(parse(xml),meta['duration'],bucket,a.top))
    print(f"{meta['title']}  {result['total']} danmaku, {bucket}s buckets\n{result['spark']}")
    for k in result['peaks']:print(f"peak  {k['at']:>6} {k['count']:>5}  "+' / '.join(k['samples'][:5]))
    print('quiet '+'  '.join(f"{k['at']}({k['count']})" for k in result['quiet']))
    if a.out:a.out.write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding='utf-8')
    if a.png:png(result['counts'],bucket,a.png)

if __name__=='__main__':main()
