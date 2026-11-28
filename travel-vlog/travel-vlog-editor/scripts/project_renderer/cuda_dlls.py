"""Optional Windows CUDA and FFmpeg setup; safe on CPU-only hosts."""
import os, glob, site
_HANDLES = []
if hasattr(os, "add_dll_directory"):
    for sp in site.getsitepackages():
        for d in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
            _HANDLES.append(os.add_dll_directory(d))
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
FF = os.environ.get("VLOG_FFMPEG_DIR", "")
if os.path.isdir(FF):
    os.environ["PATH"] = FF + os.pathsep + os.environ.get("PATH", "")
