# Shake score of a clip window: high-frequency jitter of frame-to-frame motion (pixels at 320x180).
import cuda_dlls
import subprocess, numpy as np
def shake_score(src, a, d):
    import cv2
    d = min(d, 4.0)
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-ss", f"{a:.2f}", "-t", f"{d:.2f}", "-i", src, "-vf", "fps=15,scale=320:180,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    n = len(raw) // (320 * 180)
    if n < 6: return 0.0
    fr = np.frombuffer(raw[:n * 320 * 180], np.uint8).reshape(n, 180, 320).astype(np.float32)
    win = cv2.createHanningWindow((320, 180), cv2.CV_32F)
    mv = np.array([cv2.phaseCorrelate(fr[k], fr[k + 1], win)[0] for k in range(n - 1)])
    acc = np.diff(mv, axis=0)                      # change in motion = jitter, smooth pans stay ~0
    return float(np.median(np.hypot(acc[:, 0], acc[:, 1])))
if __name__ == "__main__":
    import sys, json, csv
    edl = json.load(open(sys.argv[1], encoding="utf-8"))
    idx = {int(r[0]): r[1] for r in csv.reader(open(edl["index_csv"], encoding="utf-8"))}
    for ch in edl["chapters"]:
        for s in ch["segments"]:
            print(s["i"], s["in"], round(shake_score(edl["source_dir"] + "/" + idx[s["i"]], s["in"], s["dur"]), 2), flush=True)
