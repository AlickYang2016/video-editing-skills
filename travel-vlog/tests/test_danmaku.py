import pathlib, sys, unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'travel-vlog-editor'/'scripts'))
from danmaku_curve import parse, curve, peaks, quiet, report, clock

XML='''<?xml version="1.0" encoding="UTF-8"?><i><chatid>1</chatid>
<d p="1.5,1,25,16777215,0,0,a,1,10">开头</d><d p="2.0,1,25,16777215,0,0,a,2,10">hi</d>
<d p="95.2,1,25,16777215,0,0,a,3,10">接</d><d p="96.0,1,25,16777215,0,0,a,4,10">接</d>
<d p="97.1,1,25,16777215,0,0,a,5,10">上岸</d><d p="bad,1">skip</d><d p="179.9,1,25,0,0,0,a,6,10">end</d></i>'''

class Danmaku(unittest.TestCase):
    def test_parse_skips_malformed_and_sorts(self):
        points=parse(XML.encode())
        self.assertEqual(len(points),6);self.assertEqual(points[0],(1.5,'开头'))
    def test_curve_peak_and_quiet(self):
        points=parse(XML.encode());counts=curve(points,180,30)
        self.assertEqual(counts,[2,0,0,3,0,1])
        self.assertEqual(peaks(counts,1),[3])
        self.assertNotIn(0,quiet(counts,30,3))
    def test_last_point_stays_in_range(self):
        self.assertEqual(curve([(200.0,'x')],180,30)[-1],1)
    def test_report_samples(self):
        r=report(parse(XML.encode()),180,30,n=1)
        self.assertEqual(r['peaks'][0]['at'],'1:30');self.assertEqual(r['peaks'][0]['samples'],['接','接','上岸'])
        self.assertEqual(clock(61.9),'1:01')

if __name__=='__main__':unittest.main()
