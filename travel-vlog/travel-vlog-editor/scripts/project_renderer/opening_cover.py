# Cover-style opening title (style A, OPEN-04): a full-frame transparent PNG that render_p.py lays over the title-card
# shot (segment overlay {"full": true}). Same type as the covers: libass cannot reach the bold weight of
# the variable Noto Serif SC, so the block is drawn here with PIL.
#   left x=120: place name Noto Serif SC wght 700, 200 px, top at 0.25 H; white rule 354x2 under it; spaced uppercase English
#   Georgia Bold 40; hook Noto Serif SC 700, 54 px; "上集：…" Microsoft YaHei 30 (EP02 on); series tag "<系列名> · EPxx"
#   Microsoft YaHei Bold 34 at (120, 60); vertical local name Noto Serif SC wght 900, 76 px, 90 px step, right edge 110 px, top 70.
#   Readability: a black left-to-right fade, alpha 110/255 at x=0 falling as (1 - x / 0.55 W)^1.6 to 0; text shadow blur 6,
#   alpha 170, offset (3, 4). No letterbox bars.
# usage (module): make(out_png, zh, en, hook, jp, tag, prev=None, W=1920, H=1080)
import sys, json
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from renderer_config import font_path
def serif(sz, wght):
    f = ImageFont.truetype(font_path("NotoSerifSC-VF.ttf", "NotoSerifCJKsc-Black.otf", "NotoSerifSC-Black.otf"), sz)
    try: f.set_variation_by_axes([wght])
    except Exception: pass
    return f
def make(out, zh, en, hook=None, jp=None, tag=None, prev=None, W=1920, H=1080):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = Image.new("L", (W, H)); gd = ImageDraw.Draw(g)
    for x in range(W): gd.line((x, 0, x, H), fill=int(110 * max(0, 1 - x / (W * 0.55)) ** 1.6))
    img.alpha_composite(Image.merge("RGBA", (Image.new("L", (W, H)),) * 3 + (g,)))
    X, y_t = 120, int(H * 0.25)
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(txt)
    tf = serif(200, 700); d.text((X, y_t), zh, font=tf, fill="white"); bb = d.textbbox((X, y_t), zh, font=tf)
    y = bb[3] + 30
    d.rectangle((X, y, X + 354, y + 2), fill="white"); y += 26
    d.text((X, y), "  ".join(en.upper()), font=ImageFont.truetype(font_path("georgiab.ttf", "DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf"), 40), fill="white"); y += 70
    if hook: d.text((X, y), hook, font=serif(54, 700), fill="white"); y += 84
    if prev: d.text((X, y), prev, font=ImageFont.truetype(font_path("msyh.ttc", "NotoSansCJKsc-Regular.otf", "NotoSansCJK-Regular.ttc", "SourceHanSansSC-Regular.otf"), 30), fill=(240, 240, 240, 235))
    if jp:
        vy, vf = 70, serif(76, 900)
        for ch in jp:
            if ch == " ": vy += 34; continue
            d.text((W - 110, vy), ch, font=vf, fill="white", anchor="ra"); vy += 90
    if tag: d.text((X, 60), tag, font=ImageFont.truetype(font_path("msyhbd.ttc", "NotoSansCJKsc-Bold.otf", "NotoSansCJK-Bold.ttc", "SourceHanSansSC-Bold.otf"), 34), fill="white")
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sh.putalpha(txt.getchannel("A").point(lambda v: int(v * 170 / 255)))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)), (3, 4)); img.alpha_composite(txt)
    img.save(out)
    return out
if __name__ == "__main__":
    j = json.load(open(sys.argv[1], encoding="utf-8")); make(**j)
