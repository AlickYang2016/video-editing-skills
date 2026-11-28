import importlib.util
from pathlib import Path
import tempfile
import unittest

PATH = Path(__file__).resolve().parents[1] / 'travel-vlog-editor/scripts/project_renderer/replay_composite.py'
spec = importlib.util.spec_from_file_location('replay_composite', PATH)
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


class ReplayValidationTests(unittest.TestCase):
    def test_changed_dependency_and_existing_output_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, ass, graph = [root / n for n in ('body', 'subs.ass', 'filter')]
            for path in (source, ass, graph):
                path.write_bytes(b'original')
            item = lambda path: dict(path=str(path), sha256=replay.digest(path))
            recipe = dict(inputs=[item(source)], filter=item(graph), dependencies=[item(ass)], duration=1)
            output = root / 'result.mp4'
            self.assertEqual(replay.validate(recipe, output), output.resolve())
            ass.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Input changed'):
                replay.validate(recipe, output)
            output.write_bytes(b'preserve')
            with self.assertRaises(FileExistsError):
                replay.validate(recipe, output)
            self.assertEqual(output.read_bytes(), b'preserve')
