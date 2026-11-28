# Layout presets and tradeoffs

Canvas and caption layouts that have been used, with what each costs. They are starting points for a
project to choose from, not a layout every project has to use (SKILL.md §六 on reading the numbers).

**3:4 portrait preset (the first approved project).** A 1080×1440 canvas with a complete 16:9 image at
y=190..798. English place labels 60 px, Chinese 34 px; subtitles Chinese 50 px, English/French/Japanese
42 px; up to two lines per language in a separate lower region. White text and a restrained red glow kept
labels legible; fact corrections replaced the top header instead of covering the subject. Its
English-largest labels belonged to that project. Later series choose their label by series: trips in
Japan keep the variety-show kanji label (`series-style.md`), trips outside Japan use the Chinese-first
typewriter label (`place-title-animation.md`). This preset is proven but not
optimal: it leaves a lot of empty space and makes the footage small.

**A larger picture.** A later wish was to try a smaller but still readable subtitle area, a larger picture,
and a 16:9 preview. Keep both versions and test one short before changing all cuts. In a fixed 3:4 canvas a
larger image needs a real tradeoff: modest cropping of unimportant top/bottom areas, a different canvas
ratio, or carefully placed overlays. Shrinking subtitles alone does not enlarge a full-width uncropped 16:9
image (its width already fixes its height); show the actual tradeoff.

**Landscape.** A 1920×1080 canvas, a 16:9 picture in its own region and a wide caption region. Wider lines
wrap less, but four languages still take space. Check on a phone. Where no clear region can hold all
languages legibly, offer alternatives such as fewer burned-in languages plus selectable SRTs rather than
quietly using tiny text.

**The helper** takes configurable `canvas`, `video_rect`, `caption_rect`, fonts, line height and language
order. It letterboxes source footage into the video rectangle without stretching, and rejects caption
geometry collisions or text overflow. Header/footer and facts sit outside the picture and have to fit their
regions too.

**Line breaks and covers.** Put explicit line breaks in only after checking the real font metrics. Avoid a
Japanese opening bracket at a line end and closing marks, French closing quotes or punctuation alone on a
line. A subtitle that does not fit is fixed by balancing its lines, condensing the translation or splitting
it at a pause, not by shrinking the font for everything. Shorten a long label rather than flatten its
hierarchy. Covers follow the full-frame preset
(`series-style.md`, Covers): the frame fills the canvas and a 4:3 cover is
cropped from the 16:9 source keeping the main subject (`COVER_CX`), without stretching. Only a cover made
with `COVER_BARS=1` (the earlier letterbox style) keeps the whole source frame: fit both width and height,
then centre, so a 4:3 cover does not get a computed 16:9 width wider than its canvas.
