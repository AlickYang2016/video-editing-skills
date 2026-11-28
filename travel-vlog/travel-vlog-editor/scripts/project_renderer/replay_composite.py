"""Replay an explicitly saved final composite without rebuilding shots or captions.

The local recipe supplies ordered inputs, their hashes, the final filter graph,
external graph dependencies and output duration. It is private project state.
This does not certify the original edit or invent missing historical evidence.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def validate(recipe, output):
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    if not recipe.get('inputs') or float(recipe['duration']) <= 0:
        raise ValueError('Explicit inputs and positive duration are required')
    for item in recipe['inputs'] + [recipe['filter']] + recipe.get('dependencies', []):
        path = Path(item['path']).resolve()
        if path == output:
            raise ValueError('Output aliases an input')
        if digest(path) != item['sha256']:
            raise ValueError(f'Input changed: {path}')
    return output


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('recipe', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--progress', type=Path)
    a = p.parse_args(argv)
    recipe = json.loads(a.recipe.read_text(encoding='utf-8-sig'))
    output = validate(recipe, a.output)
    manifest = output.with_suffix('.replay.json')
    if manifest.exists():
        raise FileExistsError(manifest)
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = ['ffmpeg', '-hide_banner', '-v', 'warning', '-n', '-reinit_filter', '0']
    for item in recipe['inputs']:
        cmd += item.get('options', []) + ['-i', item['path']]
    cmd += ['-/filter_complex', recipe['filter']['path'], '-map', '[vout]', '-map', '[aout]',
            '-c:v', 'h264_nvenc', '-preset', 'p5', '-cq', '19', '-b:v', '0',
            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '256k', '-movflags', '+faststart',
            '-t', str(recipe['duration'])]
    if a.progress:
        a.progress.parent.mkdir(parents=True, exist_ok=True)
        cmd += ['-progress', str(a.progress), '-stats_period', '2']
    cmd.append(str(output))
    started = datetime.datetime.now().astimezone().isoformat()
    # optional progress notifier (slack_board.py); does nothing unless you provide one
    try: import slack_board
    except ImportError: slack_board = type("slack_board", (), {"start": staticmethod(lambda *a, **k: type("NoBoard", (), {"__getattr__": lambda s, n: (lambda *a, **k: None)})())})   # slack_board.py was not copied along: render without a board
    board = slack_board.start(output.stem + '｜重放合成', [('mix', '合成', None)])
    if a.progress:
        board.follow('mix', str(a.progress), float(recipe['duration']))
    else:
        board.start('mix')
    subprocess.run(cmd, check=True)
    revision = subprocess.run(['git', '-C', str(Path(__file__).parent), 'rev-parse', 'HEAD'],
                              capture_output=True, text=True, check=True).stdout.strip()
    # Record precisely what ran; no automatic new edits or audio normalization pass.
    evidence = dict(complete=True, started_at=started,
                    completed_at=datetime.datetime.now().astimezone().isoformat(),
                    skill_commit=revision, video=str(output), video_sha256=digest(output),
                    renderer_sha256=digest(Path(__file__).with_name('render_p.py')),
                    replay_helper_sha256=digest(__file__), recipe_sha256=digest(a.recipe),
                    recipe=recipe, command=cmd)
    with manifest.open('x', encoding='utf-8') as f:
        json.dump(evidence, f, ensure_ascii=False, indent=2)
    board.ok()
    print(f'DONE {output}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
