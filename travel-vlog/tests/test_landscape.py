import json, os, pathlib, sys, tempfile, unittest

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'travel-vlog-editor'/'scripts'))
from landscape import compile_ass, status, audit_caption_positions, evidence_dir, qa_gate

class Landscape(unittest.TestCase):
    def config(self):
        f=pathlib.Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf'
        if not f.exists(): self.skipTest('Local Arial font required for layout test')
        return dict(fonts={k:dict(path=str(f),family='Arial') for k in ('zh','en','label_zh','label_en')},
                    captions=[dict(start=1,end=3,zh='Museum',en='An aircraft.',fr='EXCLUDED_FRENCH',ja='EXCLUDED_JAPANESE')],
                    labels=[],facts=[],segments=[dict(frames=300)],title_en='MUSEUM',title_zh='Museum',region='REGION')

    def test_only_requested_languages_exported(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d);self.assertEqual(compile_ass(self.config(),p),14)
            all_text=''.join(f.read_text(encoding='utf-8-sig') for f in p.iterdir())
            self.assertNotIn('EXCLUDED_',all_text)
            self.assertEqual(set(json.loads((p/'captions.json').read_text())[0]),{'start','end','zh','en'})

    def test_caption_moves_away_from_active_label(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d);c=self.config();c['labels']=[dict(start=2,end=4,en='MUSEUM',zh='Museum')]
            compile_ass(c,p);g=json.loads((p/'caption_geometry.json').read_text())[0]
            self.assertEqual(g['width'],900)
            self.assertGreater(g['x']-g['width']/2,890)

    def test_unbounded_text_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.config();c['captions'][0]['en']='unreadable '*100
            with self.assertRaises(ValueError):compile_ass(c,pathlib.Path(d))

    def test_placard_caption_cannot_cover_fact_card(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.config();c['captions'][0]['position']='top'
            c['facts']=[dict(start=1,end=3,zh='Fact',en='Verified fact')]
            with self.assertRaises(ValueError):compile_ass(c,pathlib.Path(d))
            c['captions'][0]['position']='top_left'
            compile_ass(c,pathlib.Path(d))
            g=json.loads((pathlib.Path(d)/'caption_geometry.json').read_text())[0]
            self.assertLess(g['x']+g['width']/2,1000)

    def test_monitor_status_and_detailed_stage(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'progress.json';c=dict(progress_meta=str(p))
            status(c,'BUILDING_SEGMENTS',completed_units=3,total_units=45)
            progress=json.loads(p.read_text())
            self.assertEqual(progress['status'],'running')
            self.assertEqual(progress['phase'],'BUILDING_SEGMENTS')
            self.assertEqual(progress['completed_units'],3)
            status(c,'TECHNICAL_PASS_VISUAL_REVIEW_REQUIRED')
            self.assertEqual(json.loads(p.read_text())['status'],'completed')

    def test_unjustified_upper_caption_rejected(self):
        g=dict(start=1,end=3,position='top',top=70,bottom=220)
        with self.assertRaises(ValueError):audit_caption_positions({'require_obstruction_for_top':True},[g])

    def test_delayed_return_rejected(self):
        c=dict(require_obstruction_for_top=True,caption_obstructions=[dict(start=1,end=2,reason='Readable plaque')])
        with self.assertRaises(ValueError):audit_caption_positions(c,[dict(start=1,end=4,position='top',top=70,bottom=220)])

    def test_language_gap_and_bottom_are_applied(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.config();c['caption_style']=dict(language_gap=14,bottom=1060)
            p=pathlib.Path(d);compile_ass(c,p)
            g=json.loads((p/'caption_geometry.json').read_text())[0]
            self.assertEqual(g['bottom'],1060)
            self.assertEqual(g['bottom']-g['top'],80+62+14)

    def test_evidence_folder_follows_output_name(self):
        a,b=evidence_dir(pathlib.Path('out/EP01_v5.mp4')),evidence_dir(pathlib.Path('out/EP01_v6.mp4'))
        self.assertNotEqual(a,b);self.assertEqual(a.parent,pathlib.Path('out'));self.assertIn('EP01_v5',a.name)

    def test_qa_gate_raises_clear_errors(self):
        v=dict(width=1920,height=1080,r_frame_rate='30/1',duration='10.0');a=dict(duration='10.0')
        qa_gate(v,a,10.0,-16.0,-2.0,True,[])
        with self.assertRaisesRegex(ValueError,'loudness'):qa_gate(v,a,10.0,-20.0,-2.0,True,[])
        with self.assertRaisesRegex(ValueError,'1280x720'):qa_gate(dict(v,width=1280,height=720),a,10.0,-16.0,-2.0,True,[])
        with self.assertRaisesRegex(ValueError,'audio_master'):qa_gate(v,a,10.0,-16.0,-2.0,False,[])

if __name__=='__main__':unittest.main()
