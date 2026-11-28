"""Local renderer configuration. No project files are required merely to import."""
import csv, hashlib, json, os, platform
from pathlib import Path
VERSION = "2026-11-08"   # bump when a change alters rendered pixels or sound: it is part of every cache key (segments, composites, mix)
TOOLS = os.environ.get("VLOG_TOOLS", str(Path(__file__).parent))
PROJECT = os.environ.get("VLOG_PROJECT", str(Path.cwd()))
_default_fonts = str(Path(os.environ["WINDIR"]) / "Fonts") if os.environ.get("WINDIR") else ("/Library/Fonts" if platform.system() == "Darwin" else "/usr/share/fonts")
FONT_DIR = os.environ.get("VLOG_FONT_DIR", _default_fonts)
ENCODER = os.environ.get("VLOG_ENCODER", "h264_nvenc")   # the renderer is used on Windows + NVIDIA; libx264 works but is many times slower
ENC_ARGS = {"h264_nvenc": ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-b:v", "0"],
            "hevc_nvenc": ["-c:v", "hevc_nvenc", "-preset", "p5", "-cq", "21", "-b:v", "0"],
            "libx264": ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]}.get(ENCODER, ["-c:v", ENCODER])
def load_json(name, default):
    path = Path(PROJECT) / "work" / name
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default

def registry_rows():
    path = Path(PROJECT) / "work" / "系列总表.csv"
    if not path.is_file(): return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))

def font_path(*names):
    """First existing font file among the candidates (searched in FONT_DIR, the per-user Windows font folder and a few Linux dirs).
    Raises FileNotFoundError naming every candidate: a missing font must not silently change the look of a label."""
    dirs = [FONT_DIR, os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
            "/usr/share/fonts", "/usr/share/fonts/truetype", "/usr/local/share/fonts", os.path.expanduser("~/.fonts")]
    for n in names:
        if os.path.isabs(n) and os.path.isfile(n): return n
        for d in dirs:
            p = os.path.join(d, n)
            if d and os.path.isfile(p): return p
    raise FileNotFoundError("none of these fonts is installed (set VLOG_FONT_DIR): " + ", ".join(names))

def fingerprint(*parts, files=()):
    """Short stable hash of settings plus the size/mtime of the given files; the cache identity of a rendered piece."""
    h = hashlib.sha256(json.dumps([VERSION, *parts], sort_keys=True, ensure_ascii=False, default=str).encode())
    for f in files:
        try: st = os.stat(f); h.update(f"{os.path.basename(f)}:{st.st_size}:{st.st_mtime_ns}".encode())
        except OSError: h.update(f"{f}:missing".encode())
    return h.hexdigest()[:12]
