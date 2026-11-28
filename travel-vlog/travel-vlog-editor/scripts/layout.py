"""Measured, punctuation-aware caption layout, adapted from the reviewed workflow."""
import re
from PIL import Image, ImageDraw, ImageFont, ImageFilter

CLOSE = '，。！？、；：,.!?;:»”）)]…」』】'
OPEN = '«“（([「『【'

def wrap(text, font, width):
    if '\n' in text:
        return [line for part in text.splitlines() for line in wrap(part, font, width)]
    if font.getlength(text) <= width:
        return [text]
    cuts = [m.start() for m in re.finditer(' ', text)] if ' ' in text else range(1, len(text))
    candidates = []
    for cut in cuts:
        a, b = text[:cut].strip(), text[cut:].strip()
        if not a or not b or b[0] in CLOSE or a[-1] in OPEN:
            continue
        wa, wb = font.getlength(a), font.getlength(b)
        if max(wa, wb) <= width:
            candidates.append((abs(wa-wb), a, b))
    if not candidates:
        raise ValueError('Caption requires editorial shortening or verified cue splitting: '+text)
    _, a, b = min(candidates)
    return [a, b]

def safe_text(text):
    if any(c in text for c in '{}\\\r'):
        raise ValueError('ASS control characters are not allowed in caption text')
    return text

def font(cfg, key, size):
    return ImageFont.truetype(cfg['fonts'][key]['path'], size)

def caption_rows(cfg, cue):
    x, y, width, height = cfg['caption_rect']
    rows = []
    for lang in cfg['languages']:
        text = safe_text(cue[lang])
        size = cfg['sizes'][lang]
        lines = wrap(text, font(cfg, lang, size), width-32)
        rows.extend((lang, line, size) for line in lines)
    total = len(rows)*cfg['line_height']+(len(cfg['languages'])-1)*cfg['language_gap']
    if total > height:
        raise ValueError('Four-language caption block overflows; revise text or layout')
    pos = y+(height-total)/2
    result, last = [], None
    for lang, line, size in rows:
        if last and last != lang:
            pos += cfg['language_gap']
        result.append((lang, line, size, x+width/2, pos))
        pos += cfg['line_height']
        last = lang
    return result

def header(cfg, shot):
    w, h = cfg['canvas']
    image = Image.new('RGBA', (w, h), (12, 16, 19, 255))
    draw = ImageDraw.Draw(image)
    x, y, vw, vh = cfg['video_rect']
    top = cfg['header']
    for text, key, size, xy in [(cfg['region'], 'en', top['region_size'], top['region_pos']),
                               (shot['label_en'], 'label_en', top['en_size'], top['en_pos']),
                               (shot['label_zh'], 'zh', top['zh_size'], top['zh_pos'])]:
        f = font(cfg, key, size)
        box = draw.textbbox(tuple(xy), text, font=f)
        if box[0] < 0 or box[2] > w-16 or box[3] > y-8:
            raise ValueError('Header exceeds its region; shorten the label')
        if key == 'label_en':
            glow = Image.new('RGBA', image.size)
            ImageDraw.Draw(glow).text(tuple(xy), text, font=f, fill='white', stroke_width=4,
                                     stroke_fill=(210, 35, 56, 220))
            image = Image.alpha_composite(image, glow.filter(ImageFilter.GaussianBlur(5)))
            draw = ImageDraw.Draw(image)
        draw.text(tuple(xy), text, font=f, fill='white')
    image.paste((0, 0, 0, 0), (x, y, x+vw, y+vh))
    return image
