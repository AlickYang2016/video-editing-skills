"""What still stops render_p.py and what no longer does (qa.md): TRN-05 is a note, CUT-03 can be waived with cut_ok.

render_p.py runs as a script, so these tests lift the exact statements out of its main block with ast and run them on a
synthetic EDL; nothing is rendered and no project data is needed."""
import ast, contextlib, io, json, pathlib, sys, unittest
from unittest.mock import patch

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / 'travel-vlog-editor' / 'scripts'
RENDER = SCRIPTS / 'project_renderer' / 'render_p.py'


def main_block():
    tree = ast.parse(RENDER.read_text(encoding='utf-8'))
    return next(n for n in tree.body if isinstance(n, ast.If) and '__main__' in ast.unparse(n.test)).body


def names(node):
    return {t.id for t in ast.walk(node) if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store)}


def lift(first, last):
    """The statements of the main block from the one assigning `first` to the one that mentions `last`, as code."""
    body = main_block()
    i = next(k for k, n in enumerate(body) if first in names(n))
    j = next(k for k, n in enumerate(body) if k >= i and last in ast.unparse(n))
    return compile(ast.Module(body=body[i:j + 1], type_ignores=[]), str(RENDER), 'exec')


def run(code, **ns):
    out = io.StringIO()
    ns.setdefault('sys', sys); ns.setdefault('json', json)
    with contextlib.redirect_stdout(out):
        exec(code, ns)
    return ns, out.getvalue()


class Trn05(unittest.TestCase):
    code = lift('ROUTE_MODES', 'NOTE TRN-05')

    def test_missing_or_unknown_mode_is_a_note_not_an_exit(self):
        edl = dict(route=['A', 'B', 'C', 'D'], route_modes=['train', 'boat'], chapters=[dict(title='x', stop=1, segments=[])])
        ns, out = run(self.code, edl=edl, route=edl['route'], VERT=False)
        self.assertEqual([(x['leg'], x['mode']) for x in ns['plain_legs']], [(2, 'boat'), (3, None)])
        self.assertIn('NOTE TRN-05', out)
        self.assertIn('2 B -> C (boat)', out)
        self.assertIn('3 C -> D (missing)', out)
        self.assertEqual((ns['leg_mode'](1), ns['leg_mode'](2), ns['leg_mode'](3)), ('train', None, None))

    def test_named_modes_print_nothing(self):
        edl = dict(route=['A', 'B'], route_modes=['plane'], chapters=[])
        ns, out = run(self.code, edl=edl, route=edl['route'], VERT=False)
        self.assertEqual((ns['plain_legs'], out), ([], ''))

    def test_every_map_mode_is_known_to_the_strip_with_an_icon(self):
        sys.path.insert(0, str(SCRIPTS / 'project_renderer'))
        import route_map
        text = RENDER.read_text(encoding='utf-8')
        modes = sorted(route_map.MODE)
        edl = dict(route=['S%d' % i for i in range(len(modes) + 1)], route_modes=modes, chapters=[])
        ns, out = run(self.code, edl=edl, route=edl['route'], VERT=False)
        self.assertEqual((ns['plain_legs'], out), ([], ''))   # shinkansen, tram ...: no NOTE on the strip
        for m in modes:
            icon = ns['STRIP_ICON'].get(m, m)
            self.assertIn(f'"{icon}": "m ', text, f'{m} -> {icon} has no strip icon')
        self.assertEqual((ns['STRIP_ICON']['shinkansen'], ns['STRIP_ICON']['tram']), ('train', 'train'))

    def test_the_render_no_longer_exits_on_trn05(self):
        text = RENDER.read_text(encoding='utf-8')
        self.assertNotIn('sys.exit(f"TRN-05', text)
        self.assertIn('trn05_plain_legs=plain_legs', text)   # recorded in render_manifest.json effects
        self.assertIn('if md: ass.append', text)             # no vehicle icon for an unknown leg

    def test_map_inset_draws_an_unknown_leg_without_a_vehicle(self):
        sys.path.insert(0, str(SCRIPTS / 'project_renderer'))
        import route_map
        from PIL import ImageDraw, ImageFont
        stops = {'Stop A': (10.0, 20.0), 'Stop B': (10.2, 20.3), 'Stop C': (10.4, 20.6)}
        with patch.object(route_map, 'land', return_value=[]), patch.object(route_map, 'font', side_effect=lambda *a: ImageFont.load_default()), \
                patch.object(route_map, 'serif', side_effect=lambda *a: ImageFont.load_default()), patch.dict(route_map.LL, stops):
            image, _ = route_map.base(['Stop A', 'Stop B', 'Stop C'], ['boat', None])   # unknown modes: no legend entry, no KeyError
            route_map.seg_line(ImageDraw.Draw(image), (10, 10), (80, 30), None, 1)
            self.assertIsNotNone(image.getbbox())
            saved = []
            with patch.object(route_map, 'vehicle', side_effect=AssertionError('no vehicle for an unknown leg')), \
                    patch.object(route_map.subprocess, 'run', side_effect=lambda *a, **k: saved.append(a)), \
                    patch.object(route_map.os, 'makedirs'), patch.object(route_map.os, 'listdir', return_value=[]), \
                    patch.object(route_map.os, 'rmdir'), patch('PIL.Image.Image.save'):
                route_map.clip(['Stop A', 'Stop B', 'Stop C'], ['boat'], 2, 'leg.mov')   # leg 2 has no mode at all
            self.assertEqual(len(saved), 1)


class Cut03(unittest.TestCase):
    code = lift('_cut_check', 'CUT-03 coverage')

    def ns(self, seg):
        edl = dict(chapters=[dict(segments=[seg])])
        clause = [[0.0, 40.0, 'one very long sentence that is not over yet.']]   # too long to snap to: the cut at 20 s stays inside it
        cov = []
        qa = type('qa', (), {'cut_coverage': staticmethod(lambda e, i, s: cov.append(1) or dict(status='PASS'))})
        return dict(edl=edl, index={1: 'clip.mp4'}, src_dir='.', probe_dur=lambda f: 60.0, sentences=lambda f: clause,
                    qa_exports=qa, os=__import__('os'))

    def test_a_cut_inside_a_sentence_stops_before_encoding(self):
        with self.assertRaises(SystemExit) as stop:
            run(self.code, **self.ns(dict(i=1, mode='talk', clipdur=60.0, **{'in': 20.0, 'dur': 2.0})))
        self.assertIn('CUT-03', str(stop.exception))
        self.assertIn('cut_ok', str(stop.exception))

    def test_cut_ok_waives_one_cut_and_records_it(self):
        ns, out = run(self.code, **self.ns(dict(i=1, mode='talk', clipdur=60.0, cut_ok='he trails off; the rest is wind', **{'in': 20.0, 'dur': 2.0})))
        self.assertEqual(len(ns['cut_ok']), 1)
        self.assertEqual(ns['cut_ok'][0]['reason'], 'he trails off; the rest is wind')
        self.assertIn('CUT-03 waived seg 1', out)
        self.assertIn('CUT-03 coverage', out)
        self.assertIn('cut_ok=cut_ok', RENDER.read_text(encoding='utf-8'))   # recorded in render_manifest.json effects


if __name__ == '__main__':
    unittest.main()
