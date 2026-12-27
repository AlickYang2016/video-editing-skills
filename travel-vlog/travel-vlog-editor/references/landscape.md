# Reframe an approved full edit in landscape

How to use `scripts/landscape.py`, the helper that re-renders an already approved edit as a 1920×1080 /
30 fps landscape version with Chinese and English captions. It is a how-to for that one case; a new
episode is cut with the project renderer instead (`scripts/project_renderer/README.md`).

Run `scripts/landscape.py <local-config.json> --preview`, look at the actual frames, then run the same
command without `--preview`. The helper copies the approved master audio without re-encoding. It cannot
remove baked-in captions from a finished video: it needs the original sources and the approved timeline.

## Configuration
The JSON stays outside the skill repository. Fields the script reads (it errors without the first group):

- `work_dir`, a new version folder; `output`, a new MP4 path (an existing output is refused). QA and
  subtitle evidence are copied next to it into `<output name>_检查与字幕`. `ffmpeg`, `ffprobe`, `encoder`
  (`h264_nvenc` or `libx264`).
- `audio_master`: the already mastered full edit. Video and audio share the same source intervals; the
  helper compares encoded audio hashes.
- `segments`: ordered objects with `source`, `start` (source seconds), `frames` (approved integer frame
  count at 30 fps), `timeline` (start seconds), optional `skin_smooth`. Where a source interval reaches EOF,
  use the approved frame count; do not invent missing frames.
- `captions`: timeline `start`, `end`, `zh`, `en`. Keep verified cue times. Optional `position`: `bottom`,
  `top`, or `top_left` for reviewed close-ups whose plaques need the lower frame (`top_left` leaves room for
  a fact card on the right). Only Chinese and English are rendered; a project with Chinese / English /
  Japanese subtitles needs another renderer or a tested extension of this helper.
- `caption_style` (optional): `zh_size`, `zh_step`, `en_size`, `en_step`, `language_gap`, `bottom`. Look at
  the rendered glyphs, not only the block bounds. With `require_obstruction_for_top: true` and
  `caption_obstructions` (`start`, `end`, `reason`), the helper rejects an upper caption without a stated
  reason and one that returns more than 0.75 s late. `caption_position_audit.json` reports upper duration,
  bottom share, position changes and long cues; the tool cannot see what is important in the picture, so
  look at those stretches.
- `fact_max_height` (optional) allows a larger reviewed bilingual card. Long explanations read better as
  successive cards or explicit lines; raising the limit does not make a card readable.
- `labels` and `facts`: timeline `start`, `end`, `zh`, `en`; facts may keep source URLs locally. This
  helper still draws the earlier English-first label with a restrained red glow. For the label a series
  uses today (trips in Japan: variety-show kanji label, `series-style.md`; trips outside Japan: Chinese-first
  typewriter label, `place-title-animation.md`), render labels with the project's own tool or extend and
  test this helper first. During labels, captions use the lower right; otherwise the full lower width.
  Fact cards sit upper right.
- `title_en`, `title_zh`, `region`; `preview_times` in timeline seconds.
- `fonts`: `zh`, `en`, `label_en`, `label_zh`, each with `path` and installed `family`; `font_dir` for extra
  local fonts. Fonts are not downloaded.
- `progress_meta` (optional): a local JSON file for a progress monitor. An optional `state_file` receives
  updates under `full_landscape_revision`; a local project convention.

## What it does to the picture
The baseline grade and the optional skin smoothing reproduce the reviewed workflow. Smoothing works at
1080×608 before upscaling, as in the earlier treatment; other shots use the source scaled to 1920×1080. It
does not judge faces, complexion, privacy or stabilisation for you.

## Inserting something into an approved edit
Only when the creator asks for an insertion: prepare an edited audio master first and show that the kept source
intervals, their order and the decoded audio around the insertion are unchanged. Shift later cue, card and
chapter times by the inserted length and describe the change in `edit_description`. The QA field
`audio_master_bitstream_identical` compares the output with the supplied master, not with an earlier
version.

## Checks
The helper's technical gate stops on real breakage: wrong size or frame rate, a source frame-count or
duration mismatch, video and audio lengths more than 0.5 s apart, loudness outside −16 ± 1 LUFS, true
peak above −1 dBFS, an audio stream that differs from the master, unexpected black, or a hash mismatch on
delivery. These match the "broken" outcome in SKILL.md §七. What it cannot judge is left to
you: look at the shot overview, the longest captions and every moment with a fact card; if an overlay hides
a face or an important exhibit, move or retime it. Listening to the whole film and publishing are separate
from these checks. For [speech review](qa.md#语音听审), use either independent listening by Astra or human listening to the current export. Both `speech_review` and the legacy `full_human_listening` field remain `NOT_CERTIFIED` in the technical report.
