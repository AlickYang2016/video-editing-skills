# Cover style demos (4:3, 1600x1200), restrained palette: white type, one accent at most, no yellow, no sticker rainbow.
# style "mag": full-bleed photo, soft bottom gradient, big calligraphy place name, spaced English, one-line hook.
# style "tv":  RETIRED (the creator rejected glow on covers); kept only to reproduce old covers. Use "film" for new covers.
#              was: Japanese-TV kanji (Mincho Black, white with blue glow) like the in-video place caption, hook line above.
# style "film" (default for Bilibili, 4:3 and COVER_169=16:9): full frame with a faint dark gradient on the left (the creator's choice,
#              same layout as the opening title card, series-style.md OPEN-04), serif title on the left, thin rule, spaced English,
#              hook, vertical local name top right, series tag top left. COVER_BARS=1 reproduces the earlier letterbox covers.
# usage: cover_demo.py <style> <video> <sec> <out.jpg> <place zh> <ENGLISH> <jp name> <hook> <tag>
import sys, os, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
st, src, ss, out, zh, en, jp, hook, tag = sys.argv[1:10]
if os.path.exists(out):
    raise FileExistsError("Use a new versioned output path: " + out)
W, H = (1920, 1080) if os.environ.get('COVER_169') else (1600, 1200)
# Font folders searched in order: COVER_FONT_DIR, system fonts, fonts installed for the current user only.
FDS = [d for d in (os.environ.get("COVER_FONT_DIR"), os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                   os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")) if d]
def F(name, size, var=None):
    path = next((os.path.join(d, name) for d in FDS if os.path.isfile(os.path.join(d, name))), None)
    if not path: raise FileNotFoundError(f"Font {name} not found in: " + "; ".join(FDS))
    f = ImageFont.truetype(path, size)
    if var: f.set_variation_by_name(var)
    return f
def F_any(names, size):   # first installed of several fonts, e.g. a bold cut with the regular one as fallback
    for i, n in enumerate(names):
        try: return F(n, size)
        except FileNotFoundError:
            if i == len(names) - 1: raise
def frame(args):   # one raw RGB frame from FFmpeg; a failure shows FFmpeg's own message
    r = subprocess.run([os.environ.get("FFMPEG", "ffmpeg"), "-v", "error", "-ss", ss, "-i", src, "-frames:v", "1", *args, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        raise RuntimeError(f"FFmpeg could not read a frame at {ss}s from {src}:\n" + r.stderr.decode("utf8", "replace")[-4000:])
    return r.stdout
def grab():
    raw = frame(["-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}:(iw-{W})*{os.environ.get('COVER_CX', '0.5')}:0"])
    im = Image.frombuffer("RGB", (W, H), raw).copy()
    im = ImageEnhance.Brightness(im).enhance(float(os.environ.get('COVER_BRIGHT', '1.0')))
    return ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.15)).enhance(1.06).convert("RGBA")
def shadow_text(im, xy, text, font, fill=(255, 255, 255, 255), blur=10, alpha=150, spacing=0, anchor="la"):
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.text((xy[0] + 3, xy[1] + 5), text, font=font, fill=(0, 0, 0, alpha), anchor=anchor)
    lay = lay.filter(ImageFilter.GaussianBlur(blur)); im.alpha_composite(lay)
    ImageDraw.Draw(im).text(xy, text, font=font, fill=fill, anchor=anchor)
def grad(im, top, bottom, a0, a1):
    g = Image.new("L", (1, H));
    for y in range(H): g.putpixel((0, y), int(a0 + (a1 - a0) * max(0, min(1, (y - top) / max(1, bottom - top)))))
    im.alpha_composite(Image.merge("RGBA", [Image.new("L", (W, H), 0)] * 3 + [g.resize((W, H))]))
im = grab() if st in ("mag", "tv") else None
if st == "mag":
    grad(im, int(H * 0.45), H, 0, 190)
    shadow_text(im, (W // 2, int(H * 0.60)), zh, F("STXINGKA.TTF", 260), anchor="mm")
    shadow_text(im, (W // 2, int(H * 0.73)), "  ".join(en.upper()), F("georgia.ttf", 44), anchor="mm", blur=6)
    shadow_text(im, (W // 2, int(H * 0.80)), hook, F("msyhbd.ttc", 58), anchor="mm", blur=8)
    d = ImageDraw.Draw(im); f = F("msyh.ttc", 34); tw = d.textlength(tag, font=f)
    d.rounded_rectangle((W // 2 - tw / 2 - 22, int(H * 0.115) - 8, W // 2 + tw / 2 + 22, int(H * 0.115) + 46), 10, outline=(255, 255, 255, 230), width=2)
    d.text((W // 2, int(H * 0.115) + 19), tag, font=f, fill=(255, 255, 255, 255), anchor="mm")
elif st == "tv":
    grad(im, int(H * 0.5), H, 0, 120)
    f = F("NotoSerifSC-VF.ttf", 210, b"Black")
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    pos = (W // 2, int(H * 0.62))
    d.text(pos, jp, font=f, fill=(40, 150, 255, 255), anchor="mm", stroke_width=26, stroke_fill=(40, 150, 255, 255))
    lay = lay.filter(ImageFilter.GaussianBlur(16)); im.alpha_composite(lay); im.alpha_composite(lay)
    ImageDraw.Draw(im).text(pos, jp, font=f, fill=(255, 255, 255, 255), anchor="mm", stroke_width=4, stroke_fill=(16, 60, 110, 255))
    shadow_text(im, (W // 2, int(H * 0.46)), hook, F("NotoSerifSC-VF.ttf", 64, b"Bold"), anchor="mm", blur=8, alpha=200)
    shadow_text(im, (W // 2, int(H * 0.775)), "  ".join(en.upper()), F("georgia.ttf", 40), anchor="mm", blur=6)
    shadow_text(im, (W // 2, int(H * 0.13)), tag, F("msyh.ttc", 36), anchor="mm", blur=6)
elif not os.environ.get("COVER_BARS"):   # film, full frame (OPEN-04): no bars; COVER_CX picks the crop for 4:3
    im = grab(); bar = 0
    g = Image.new("L", (W, H)); gd = ImageDraw.Draw(g)
    for gx in range(W): gd.line((gx, 0, gx, H), fill=int(110 * max(0, 1 - gx / (W * 0.55)) ** 1.6))
    im.alpha_composite(Image.merge("RGBA", (Image.new("L", (W, H)),) * 3 + (g,)))
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(txt)
    x, y = 120, int(H * 0.25)
    tf = F("NotoSerifSC-VF.ttf", 200, b"Bold"); d.text((x, y), zh, font=tf, fill="white"); y = d.textbbox((x, y), zh, font=tf)[3] + 30
    d.rectangle((x, y, x + 354, y + 2), fill="white"); y += 26
    d.text((x, y), "  ".join(en.upper()), font=F_any(["georgiab.ttf", "georgia.ttf"], 40), fill="white"); y += 70
    d.text((x, y), hook, font=F("NotoSerifSC-VF.ttf", 54, b"Bold"), fill="white")
    d.text((x, 60), tag, font=F_any(["msyhbd.ttc", "msyh.ttc"], 34), fill="white")
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sh.putalpha(txt.getchannel("A").point(lambda v: int(v * 170 / 255)))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)), (3, 4)); im.alpha_composite(txt)
    vt = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dv = ImageDraw.Draw(vt)   # vertical name: tight hard shadow, not the soft one
    vy, vf = 70, F("NotoSerifSC-VF.ttf", 76, b"Black")
    for ch in jp:
        if ch == " ": vy += 34; continue
        dv.text((W - 110, vy), ch, font=vf, fill="white", anchor="ra"); vy += 90
    vs = Image.new("RGBA", (W, H), (0, 0, 0, 0)); vs.putalpha(vt.getchannel("A").point(lambda v: int(v * 170 / 255)))
    im.alpha_composite(vs.filter(ImageFilter.GaussianBlur(1.2)), (3, 3)); im.alpha_composite(vt)
else:   # film with COVER_BARS=1 (earlier covers): the whole 16:9 frame sits between the bars, nothing of the shot is cropped
    PW_, PH_ = (1920, 820) if H == 1080 else (1600, 900)   # 16:9 cover: 2.35-style band; 4:3: the whole 16:9 frame
    bar = (H - PH_) // 2
    raw = frame(["-vf", f"scale={PW_}:{PH_}:force_original_aspect_ratio=decrease,pad={PW_}:{PH_}:(ow-iw)/2:(oh-ih)/2:black"])
    ph = Image.frombuffer("RGB", (PW_, PH_), raw).copy()
    ph = ImageEnhance.Brightness(ph).enhance(float(os.environ.get("COVER_BRIGHT", "1.0")))
    ph = ImageEnhance.Contrast(ImageEnhance.Color(ph).enhance(1.15)).enhance(1.06)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 255)); im.paste(ph, (0, bar))
    d = ImageDraw.Draw(im)
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); ImageDraw.Draw(lay).rectangle((0, int(H * 0.24), int(W * 0.5), int(H * 0.7)), fill=(0, 0, 0, 45))
    im.alpha_composite(lay.filter(ImageFilter.GaussianBlur(90)))   # only a faint veil behind the title, the photo stays bright
    x = 110
    shadow_text(im, (x, int(H * 0.24)), zh, F("NotoSerifSC-VF.ttf", 200, b"Bold"), blur=10)
    rule_y, english_y, hook_y = (0.50, 0.525, 0.60) if H == 1080 else (0.47, 0.495, 0.565)
    d = ImageDraw.Draw(im); d.line((x + 6, int(H * rule_y), x + 360, int(H * rule_y)), fill=(255, 255, 255, 220), width=3)
    shadow_text(im, (x + 4, int(H * english_y)), "  ".join(en.upper()), F("georgia.ttf", 40), blur=5)
    shadow_text(im, (x + 4, int(H * hook_y)), hook, F("NotoSerifSC-VF.ttf", 50, b"Medium"), blur=6)
    vmode = os.environ.get("COVER_VNAME", "crisp")
    chars = jp.replace(" ", "")
    if vmode == "bar":   # Japanese name set horizontally in the top black bar, right side
        fb = F("NotoSerifSC-VF.ttf", 40, b"Bold"); d0 = ImageDraw.Draw(im)
        d0.text((W - 60, int(bar / 2)), jp + "   " + " ".join(en.upper()), font=fb, fill=(255, 255, 255, 255), anchor="rm")
    else:
        fv = F("NotoSerifSC-VF.ttf", 70, b"Black"); colx = W - 120
        if vmode == "auto":   # column over the darkest strip of the top-right quarter
            g = im.convert("L"); best = None
            for cx in range(W - 140, int(W * 0.62), -40):
                v = sum(g.getpixel((cx, yy)) for yy in range(bar + 20, bar + 20 + 80 * len(chars), 8))
                if best is None or v < best[0]: best = (v, cx)
            colx = best[1]
        y = bar + 70
        for ch in chars:   # crisp: tight hard shadow instead of a soft dark veil
            lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
            dl.text((colx + 3, y + 3), ch, font=fv, fill=(0, 0, 0, 170), anchor="mm")
            im.alpha_composite(lay.filter(ImageFilter.GaussianBlur(1.2)))
            ImageDraw.Draw(im).text((colx, y), ch, font=fv, fill=(255, 255, 255, 255), anchor="mm"); y += 82
    ImageDraw.Draw(im).text((x + 4, int(bar / 2)), tag, font=F("msyh.ttc", 32), fill=(230, 230, 230, 255), anchor="lm")
# Optional factual location note: inside the bottom letterbox bar, or near the bottom edge on a full-frame cover.
if st == "film":
    base_y = H - bar + 38 if bar else H - 125
    note_zh = os.environ.get("COVER_NOTE_ZH", "")
    note_en = os.environ.get("COVER_NOTE_EN", "")
    drawer = ImageDraw.Draw(im)
    for text, size, font_name, yy in [
        (note_zh, 32, "msyh.ttc", base_y),
        (note_en, 23, "georgia.ttf", base_y + 45),
    ]:
        if text:
            font = F(font_name, size)
            if drawer.textlength(text, font=font) > W - 220:
                raise ValueError("Location note exceeds cover width")
            if bar:
                drawer.text((114, yy), text, font=font, fill=(230, 230, 230, 255), anchor="lm")
            else:   # over the picture: same soft shadow as the title block
                shadow_text(im, (114, yy), text, font, fill=(235, 235, 235, 255), blur=5, anchor="lm")
im.convert("RGB").save(out, quality=93); print(out)
