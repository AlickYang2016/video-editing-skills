# Series style: what the shipped series look like

The look of the creator's Bilibili travel series that have already shipped: sizes, colours, positions and
timings the renderer uses. For a later episode of these series, start from here so it matches the earlier
ones. Another series or a one-off episode may choose its own values. Everything here is a default with
its reason (SKILL.md §六 says how to read the numbers); the creator's latest word in a project wins.

**No yellow text anywhere** (a strong default, SKILL.md §四): subtitles, titles, place labels, cards, the
progress strip and covers. Reason: yellow text, English lines in particular, was judged ugly in review more
than once, and the project's acceptance file says no yellow text anywhere in the film. Text is white; the
only colours described below are small accents (a blue or red glow on kanji-style labels, a railway's own
line colour on its train icon), none of them yellow. When choosing a new accent, do not pick yellow, gold or amber for text.

## Subtitles
- **SUB-09 Languages are set per series and per platform** (每个系列、每个平台各定一套字幕语言; the
  creator's decision), not picked per episode: for example Chinese on top with the local language under it
  on one platform, English on top on another. The set goes in the
  version's config and the delivery note; a line is dropped or shrunk when the creator says so for that version.
- White text, thin outline, soft shadow.
- A caption may move up for the stretch where the bottom of the frame is busy, then comes back. Moving it
  up to the middle for legibility is fine. The delivery note names each move: why, from when, and when it
  returns to the bottom (so a reviewer can tell a deliberate move from a layout bug).

## Place labels: look
- **Trips in Japan** keep the variety-show label:
  bottom-left large Japanese kanji (「〇〇県  〇〇駅」, two spaces between levels), Noto Serif SC Black 92
  (portrait 76), slight slant (\fax-0.12), white with a small coloured glow, dark inner outline, soft
  shadow, no box; a 46-pt Chinese line above when the Chinese form differs. It slides in from the left in
  0.35 s and stays about 3–4 s (the renderer asks for 3.5 s, accepts 3.0 s when the slot is tight).
  Glow colour: cities / stations / transport blue; sights / shops / onsen / shrines red; kept small.
- **Trips outside Japan** use the Chinese-first layered label with typewriter / coordinates entrances
  (`place-title-animation.md`; the creator's decision).
- Timing in the renderer: the label fires together with the scene's first spoken line (the first talk
  line starting within 6 s of the arrival shot, else 0.4 s into that shot). For comparison, the benchmark
  videos show no label and film the station board or shop sign for 2–3 s instead; a readable sign shot can
  do the label's job (`footage-catalog.md`, `pacing-benchmarks.md`).

## Place labels: where they go (PLACE / TRN-02)
Why this matters: labels kept landing in the wrong place in review (a shrine's label shown while still at the
city's main station; a castle labelled well before the shot where it really appears; a station labelled as
the harbour). The root
cause was that the place was a chapter attribute, and a chapter is a story unit, not a place.

- **PLACE-01** (strong default) `place` is a per-shot key; the label fires on the **arrival shot**, the
  first shot that is really at that place. **Spelling and location are facts** and are checked like any
  other fact (SKILL.md §三): a label over footage shot somewhere else, or with a wrong name, is broken.
  Evidence for "really at that place" can be GPS, the picture (gate sign, landmark, station board) or the
  creator's own words. The camera usually has no GPS: missing coordinates mean **not checked**, not wrong.
  `places.json` maps label text to coordinates where known; `scripts/check_place_gps.py` compares by
  default within 300 m (1 km for stations, ports, airports). Those radii are the tool's defaults; their
  origin is not recorded.
- **PLACE-04** When the timestamps are missing or late, the picture can confirm the place: list the clip
  under the place's `verified_shots` in `places.json` with a `note` naming what in the frame shows it;
  `check_place_gps.py` then reports `picture_ok`.
- **PLACE-07** (strong default) The label agrees with what the creator says. If a place is named on camera
  near the label and it is a different place (a label 乙港码头 over 「这是甲城火车站」), the label moves to
  where the named place really appears, or a label for the named place is added. `scripts/check_speech.py
  <subs.ass> --places places.json` reports `place_said_elsewhere`; the 15 s window it uses is its default.
- **TRN-02** On the way there (train, bus, walk, ferry) the screen shows the origin and the route, not
  the destination's name; the destination's label comes on arrival.
- **PLACE-03** Narration and cards that name a place also start on or after its arrival shot, not
  during the ride there. Usually checked by eye on the label contact sheet.
- **PLACE-05** Arrival comes before what happens there: footage inside a place is not shown before its
  arrival shot. A teaser shot wanted earlier goes into the highlights (`"highlight": true`, or a chapter
  with `"highlights": true`, which `check_place_gps.py` skips). When a label would only fire after its own
  shot has ended (a very short opener pushed by the strip or the title), the renderer drops it rather than
  putting it on footage from somewhere else.
- **PLACE-06** Name the place as specifically as the footage allows (某机场 航司休息室, not just the
  airport). The local-language name sits under the Chinese in its official spelling with every accent
  (a made-up example: Saint-Éloi–Les Prés), checked on the official site or local-language Wikipedia; English one small line
  below (`place-title-animation.md`).
- **PLACE-02** A contact sheet with the first frame of every label makes all of the above quick to review.

## Automatic picture effects (on by default)
The creator decided to keep all of them; skin smoothing is on by default; each switch is recorded.
Each has a switch, and the switches used are written to `render_manifest.json` (`effects`).
- **GRADE-01** one fixed grade on every shot (contrast 1.06, saturation 1.18, brightness +0.01, light
  unsharp). `NO_GRADE=1` off.
- **BEAUTY-01** skin-only smoothing where a face is detected (cached in `decisions.json`; a shot may set
  `"beauty": true/false`). `NO_BEAUTY=1` off.
- **STAB-01** stabilisation on shots measured as handheld shake (score 1.2–4; train windows and pans left
  alone; `"stab": true/false` overrides). `NO_STAB=1` off.
- **ZOOM-01** in a talk shot of 8 s or more, every second sentence pushes in by 1/1.12 and the next pulls
  back (none in a climax / hold zone or with an inset window). `NO_ZOOM=1` off.
- **CHAPTER-FADE** each chapter's first shot opens with a 0.35 s fade from black (the one exception to
  hard cuts).

## One line of text (INFO-08)
For a short verdict or number the creator did not say on camera ("门票 30 元，学生半价"). Useful where a whole
card would be too much; it does not stand in for a line the creator did say, and cards are not rationed.
- Look in this series: Microsoft YaHei Bold 60 (portrait 50), white, 2 px dark outline, soft shadow, no
  box, glow or yellow; lower left above the subtitles; moves to the left middle (centre −60 px) while a
  place label is up. ASS style `Line`, so the check tools can tell it from subtitles and cards.
- Short and quick reads best: about 1–2 lines of up to about 12 characters, a few seconds on screen.
  `check_pace.py` notes `line_too_long` above 3 s by default (an assistant-set number, a note only).
  Recorded in `facts.json` with `"kind": "line"`. Example from the benchmarks: one of them carries well over a
  minute without speech with one line every so often.

## Info cards
- One rounded card (radius 22), translucent dark glass: ASS colour `&H4A4036&`, alpha `&H80&`; 5 px white
  bar on the left. Title Microsoft YaHei Bold 54 white; body Microsoft YaHei 40, `&HEEEEEE&`; padding
  42/30; line spacing 12.
- Top right, 60 px from the edges; slides in 40 px from the right in 0.35 s with a 0.3 s fade.
- Content: a few sentences for viewers, practical tips and pitfalls. Cards wait until a strip or label
  has faded rather than stacking with them.

## Place progress strip
The standard is not a count: the creator does not mind how often strips and chapter titles appear, as long
as they are not annoying. It shows where the route really changes (a
new city, a new mode of transport, a leg the talk makes a point of); a leg that only moves the story
along can use a short route map, one line of text, or nothing. `check_pace.py` reports the count
(`strips`) for information. For reference: benchmark episodes show 0–1 route graphics; one of the creator's
own episodes showed
the strip about ten times (`pacing-benchmarks.md`).
- **The strip stays, and may share the screen with the place label.** An episode once rendered with every
  strip dropped to make room for labels, and the creator asked for the progress strip back.
  Best case the strip rides on the ride's `passage` shot (else scene B's first shot) and has faded before
  the label fires; when it is still up, both show: the strip is a slim line at the top, the label sits
  bottom-left, and they do not touch. The label is not delayed for the strip. A two-row subtitle under the
  strip still drops the strip; `check_overlap.py` guards the geometry.
- Look: white names with small capital romanization (甲城 JIACHENG), no yellow. Current stop bold,
  visited solid white, upcoming translucent. Stops make sense (甲城港 → 丙岛 → 甲城古堡, not 甲城 → 丙岛 →
  甲城). 16:9 position: a slim line along the top edge (y≈78), 40 % of the frame wide, centred at 0.56 W;
  kept out of the lower half, where the label and subtitles live. Sizes readable on a phone: current stop
  38 px with 22 px romanization, other stops 30 / 17 px, counter 30 px; a long name shrinks only as far as
  needed. On screen about 2 s (the renderer: 0.6–2.6 s into the scene).
- **TRN-05 The icon is the kind of vehicle actually ridden.** Reason: a flight was once drawn as a train,
  and review asked for the strip to follow the transport actually used; the rough kind of vehicle is
  enough, no operator or model. A small icon rides from the previous stop while the line grows; the current stop's dot pulses; a
  "03 / 05" counter sits at the left. `route_modes` gives one of plane / train / ferry / bus / car / walk
  per leg, read from footage and tickets (airport to airport is a plane, the rail link after it a train);
  the route map's `map.modes` is the same list. **When the mode is not known, the leg is drawn as a plain
  line without an icon and the delivery note says so; the render goes on.**

## Chapter titles
- A centre chapter title helps where the story turns (a new day, a change of plan, the climax); not
  every chapter needs one, and there is no count cap (`check_pace.py` reports `chapter_titles`). For
  comparison: benchmarks 0 centre titles, the creator's episodes 7–12.
- A title that would only repeat the place is better folded into the label: title 乙港 with place
  甲国 · 乙港 → no centre title, and its subtitle (整座老城都圈在城墙里) becomes a tagline under the label's
  big name. Elsewhere the creator's own one-liner can open the scene instead.
- Placement: centre −90 px so its last line clears the bottom-left label. While a label is up, subtitles
  shift right of the label's widest line (at least MarginL 760), so names like "PROVINCE · COUNTRY" stay clear.
- At a boundary, the strip belongs to where a trip starts, the chapter title to where a story segment
  starts; the label fires on the arrival shot and is not queued behind either.

## Scene changes
- **TRN-03 Keep the changeover short.** Default: from the last meaningful moment of scene A (last word,
  reaction, subject shot) to the first of scene B, about 4 s when the bridge is graphics or a still
  picture (strip, route map, label, a still sign), about 10 s when it is moving first-person footage with
  live sound (walking up, a train window; the `passage` shot has `"moving": true`). Why: travel stretches
  were found dragging in review (the question was whether travel shots switched at least every five
  seconds); the exact seconds were left to the editor's judgment. The 4 / 10 s are measured references from
  the benchmarks (scene changes of 5–10 s bridged by speech or a line of text; the creator's own early
  episodes up to 35–40 s with several
  overlays queued), not pass marks. Strip, route map, sign shot and label ride as overlays on B's first
  shots or one short `passage` shot, not one after another.
  A leg that is itself content (the creator talks on the train, a window view, a map that explains a route
  the creator mentions) is not a changeover; mark it with `content_reason`. `check_pace.py` notes
  `transition_over_budget` with the budget it used; the editor judges, and a long one the creator keeps gets
  one line in the delivery note. The breath after the creator's last word (`cutting.md`) is part of this time, filled
  with picture.
- **TRN-04 Flash only on a change of place.** Reason: a flash is acceptable when the place changes, but
  flashing at every cut is wrong. The renderer's
  0.16 s flash (with `whoosh.wav`) fires by default only where the chapter's `place` changes; inside one
  place, shots meet with a hard cut. `NO_FLASH=1` turns every flash off. The delivery note names the
  places each flash joins.

## Route maps
- Japanese travel-site look: light blue sea, beige land, not grey. Label the seas and every stop once
  (kanji + romaji in Japan). Line style per transport with a legend; mark transfers (乗換). A small icon
  of the actual vehicle moves along the route (a themed train may get its own icon), not a dot.
- Routes follow real geography (a fact: a land journey must not be drawn floating across the sea): land legs follow the line
  actually ridden with intermediate stations as waypoints (A 站 → X 环线 → B 站 → Y 线 → C 站), on the
  map's own coastline; only ferries and flights cross water. Confirm the line from the footage; if it is
  unknown, say so.
- Useful during actual rides and when the talk mentions a route. Inserted maps complete and sharp;
  official maps preferred. Driving may use a GPS-style route animation.

## Opening title card (OPEN-04)
The opening and the cover share one layout (both full frame, no black bars), so a viewer who clicked the
cover recognises the first seconds. This replaced the earlier black-bar calligraphy title.
- **Check the title text before encoding.** The card needs the place name, its English, the hook line, the
  vertical local name and the series tag. The renderer does not stop when one is missing (it puts in an
  empty string), so look at the title frame before the full render: a bare name is a bug (it has happened).
- Full frame: the opening shot fills 16:9, sharp and steady; prefer the cover's shot when it is from this
  episode. A faint dark gradient on the left keeps the text readable.
- Left block: place name large in the cover's bold serif, pure white; English in spaced capitals; one
  short hook line. No coordinates. Top right: the local-language name set vertically, bold white with a
  tight hard shadow. Top left: series tag `<series> · EPxx` from the registry (`bilibili-upload.md`).
- On screen about 4.5 s (the renderer fades in at 0.3 s, out by 4.6 s after the cold open). White text
  only. From EP02 on, `上集：<places>` sits under the left block.
- Review: one title frame next to the 16:9 cover on the contact sheet; same layout, fonts, EP number,
  place names.

## Covers
- Both 4:3 (1600×1200) and 16:9 (1920×1080) in the OPEN-04 layout: full frame, faint dark gradient left,
  large bold serif place name, thin rule, spaced English, hook; series tag top left; vertical local name
  top right. The 4:3 is cropped from the frame keeping the main subject. The hook matches the title.
- The frame is bright and well composed; text on a landmark in it (a stone sign, a station board) is sharp
  and level; the hook sits on a calm area, not over railings or glittering water. A better frame can come
  from anywhere in the video, or a public image when the footage has none (e.g. the stone name sign of a famous bridge).
- A changed cover is saved under a new name; earlier covers are kept (the creator's files are not
  overwritten). Both sizes sit next to the video they belong to. Titles: `bilibili-upload.md`.

## Wordmark, episode links and ending
- One wordmark per series (text in series state): white, no stroke, faint shadow, same font, size and
  position every episode; in the opening it is the top-left series tag.
- From EP02 on, one small line `上集：<places>` under the title card for its whole stay (about 4.5 s), as an
  overlay that takes no time of its own (OPEN-05); the first route map starts where the previous episode
  ended. No recap montage; an approved cold open keeps the first seconds.
- **Ending (default for series that use it).** Four steps, about 15–25 s (measured reference: the
  same-format benchmarks close in about 30 s this way; the creator's 10–15 s endings had no spoken summary):
  1. the creator's own spoken verdict on the day over the last real shot (e.g. "腿走断了，但值"), not an AI line;
  2. one question to viewers (subtitle, or spoken by the creator when one was asked on camera);
  3. teaser `下集预告｜<series> EPxx · <places>` over some seconds of the next episode's real footage (the
     renderer uses 8–12 s), with the creator's own teaser line when the next episode has one; a finale shows
     `<series> · 全 N 集完｜下个系列见` (the next series is named in the pinned comment, so no re-render if
     the order changes); a single-episode series has no teaser;
  4. the channel signature (text in project state) on the last shot.
  A one-off episode may simplify this when it should not feel like a series. References,
  sources and the music list go to the pinned comment, not on screen.

## Working style
- Batch questions for the creator (`roles.md`) and keep doing everything else.
- Keep the GPU busy (NVENC/CUDA for encoding and ASR), compose with CPU decoding; resume from checkpoints.
  Cheap local checks first, but choosing shots means looking at frames (`craft.md`).
- Render progress display, notifications and posting the finished video are up to your own workflow (an
  optional notifier you provide); this file adds nothing to them.
