"""The renderer and its helpers must be self-contained in this repository and must not carry project data."""
import ast
import importlib.util
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'travel-vlog-editor/scripts'
RENDERER = ROOT / 'project_renderer'
STDLIB = set(sys.stdlib_module_names)
THIRD_PARTY = {'numpy', 'PIL', 'cv2', 'faster_whisper', 'edge_tts', 'pyJianYingDraft'}


def imported_names(path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split('.')[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split('.')[0])
    return names


class RendererModuleTests(unittest.TestCase):
    def test_every_import_in_the_renderer_folder_resolves(self):
        local = {p.stem for p in RENDERER.glob('*.py')}
        for path in RENDERER.glob('*.py'):
            for name in imported_names(path):
                if (path.name, name) == ('slack_board.py', 'render_progress'): continue   # an optional notifier the user provides, imported inside a try; without it the board is off
                self.assertTrue(name in local or name in STDLIB or name in THIRD_PARTY, f'{path.name} imports {name}, which is neither in this folder, the stdlib nor requirements.txt')

    def test_check_routes_finds_route_map(self):
        spec = importlib.util.spec_from_file_location('check_routes_probe', ROOT / 'check_routes.py')
        source = (ROOT / 'check_routes.py').read_text(encoding='utf-8')
        self.assertIn('project_renderer', source.split('import route_map')[0])

    def test_tables_are_project_data_not_code(self):
        for name in ('place_jp.py', 'route_map.py', 'render_p.py'):
            text = (RENDERER / name).read_text(encoding='utf-8')
            literal_stops = re.findall(r'"[\u4e00-\u9fff]{2,}":\s*\(?\s*\d{2}\.\d{3}', text)   # "地名": (12.3, ...) coordinate rows
            self.assertEqual(literal_stops, [], f'{name} still carries coordinate rows')
            self.assertNotRegex(text, r'\b20\d\d-\d\d-\d\d\b', f'{name} carries dated personal review notes (they belong in project state)')

    def test_place_and_map_tables_come_from_the_edl_or_project_file(self):
        sys.path.insert(0, str(RENDERER))
        with tempfile.TemporaryDirectory() as directory:
            os.environ['VLOG_PROJECT'] = directory
            for mod in ('renderer_config', 'place_jp', 'route_map'):
                sys.modules.pop(mod, None)
            import place_jp, route_map
            self.assertEqual(place_jp.label('某地'), ('某地', None, 'spot'))
            place_jp.configure({'place_jp': {'某地': ['某地  駅前', 'city']}})
            self.assertEqual(place_jp.label('某地'), ('某地  駅前', '某地', 'city'))
            route_map.configure({'map_ll': {'A': [10.1, 20.0], 'B': [10.0, 20.4]}, 'map_via': {'A|B': [[10.05, 20.2]]}, 'map_far': ['Z']})
            self.assertEqual(route_map.via('B', 'A'), [(10.05, 20.2)])
            self.assertIn('Z', route_map.FAR)
            with self.assertRaisesRegex(KeyError, 'without coordinates'):
                route_map.extent(['A', 'Unknown'])
        os.environ.pop('VLOG_PROJECT', None)

    def test_fingerprint_changes_with_settings_and_source_stat(self):
        sys.path.insert(0, str(RENDERER))
        import renderer_config as RC
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / 'clip.mp4'; src.write_bytes(b'a')
            a = RC.fingerprint(1, 'x', files=[str(src)])
            self.assertEqual(a, RC.fingerprint(1, 'x', files=[str(src)]))
            self.assertNotEqual(a, RC.fingerprint(1, 'y', files=[str(src)]))
            src.write_bytes(b'ab')
            self.assertNotEqual(a, RC.fingerprint(1, 'x', files=[str(src)]))

    def test_ending_teaser_length_follows_the_rule(self):
        sys.path.insert(0, str(RENDERER))
        import series_ending
        self.assertEqual(series_ending._teaser_len({'dur': 2.5}), 8.0)
        self.assertEqual(series_ending._teaser_len({'dur': 10}), 10.0)
        self.assertEqual(series_ending._teaser_len({}), series_ending.TEASE_DEFAULT)
        self.assertEqual(series_ending._teaser_len({'dur': 30}), 12.0)


if __name__ == '__main__':
    unittest.main()
