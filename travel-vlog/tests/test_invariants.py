import importlib.util, pathlib, sys, unittest
from PIL import ImageFont
SCRIPTS=pathlib.Path(__file__).resolve().parents[1]/'travel-vlog-editor'/'scripts'
sys.path.insert(0,str(SCRIPTS))
from layout import wrap, safe_text, CLOSE, OPEN, caption_rows
from vlog import stamp, init, load, read, write, compile_project, shots, take_lock
import tempfile

class Invariants(unittest.TestCase):
    def test_timestamp_carry(self):
        self.assertEqual(stamp(59.9996,True),'00:01:00,000')
        self.assertEqual(stamp(3599.999,False),'01:00:00.00')
    def test_no_ass_injection(self):
        with self.assertRaises(ValueError):safe_text(r'{\pos(0,0)}Injected')
    def test_balanced_closing_quotes(self):
        f=ImageFont.load_default(size=30)
        text='Petit, je le connaissais sous le nom de lanterne ».'
        rows=wrap(text,f,450)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r[0] not in CLOSE and r[-1] not in OPEN for r in rows))
        self.assertTrue(all(f.getlength(r)<=450 for r in rows))
    def test_overflow_requires_editorial_action(self):
        with self.assertRaises(ValueError):wrap('one two three four five six seven eight',ImageFont.load_default(size=40),40)
    def test_initializer_refuses_existing_project(self):
        with tempfile.TemporaryDirectory() as folder:
            root=pathlib.Path(folder);init(root)
            with self.assertRaises(ValueError):init(root)
    def test_layout_collision(self):
        with tempfile.TemporaryDirectory() as folder:
            root=pathlib.Path(folder);init(root)
            import json
            cfg=json.loads((root/'config.json').read_text());cfg['caption_rect']=[0,500,1080,600]
            # Supply a portable test font so collision validation is the failing invariant.
            for name in ('arial.ttf','DejaVuSans.ttf','Arial.ttf'):
                try:f=ImageFont.truetype(name,20);break
                except OSError:continue
            else:self.skipTest('No Arial or DejaVu Sans font installed')
            for item in cfg['fonts'].values():item['path']=str(f.path)
            write(root/'config.json',cfg)
            with self.assertRaisesRegex(ValueError,'regions'):load(root)

    def test_plan_accepts_list_or_logline_object(self):
        plan=[dict(source='example.mp4',start=0,end=4,mode='talk')]
        self.assertEqual(shots(plan),plan)
        self.assertEqual(shots(dict(logline='One sentence.',shots=plan)),plan)
        with self.assertRaises(ValueError):shots(dict(logline='No shots'))
        with tempfile.TemporaryDirectory() as folder:
            root=pathlib.Path(folder);init(root);(root/'media').mkdir();(root/'media'/'example.mp4').write_bytes(b'')
            try:cfg=load(root)
            except OSError:self.skipTest('Default Windows fonts required')
            write(root/'plan.json',dict(logline='One sentence.',shots=shots(read(root/'plan.json'))))
            self.assertEqual(len(compile_project(root,cfg)[1]),1)
    def test_stale_lock_is_taken_over(self):
        import os, subprocess
        with tempfile.TemporaryDirectory() as folder:
            lock=pathlib.Path(folder)/'seg.lock'
            dead=subprocess.Popen([sys.executable,'-c','pass']);dead.wait()
            lock.write_text(str(dead.pid));take_lock(lock)
            self.assertEqual(lock.read_text(),str(os.getpid()))
            with self.assertRaisesRegex(RuntimeError,'another process'):take_lock(lock)

if __name__=='__main__':unittest.main()
