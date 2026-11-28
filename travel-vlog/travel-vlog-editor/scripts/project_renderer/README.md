# Project renderer (REV-05)

`render_p.py` is **the** renderer: every episode of the default long-form format is rendered from this file (EDL JSON → finished episode). It is
written for Windows + FFmpeg (libass, vidstab) + an NVIDIA encoder; `VLOG_ENCODER=libx264` works but is many times slower.
Python dependencies: `requirements.txt` (Pillow, numpy; opencv and faster-whisper for the renderer; edge-tts for AI narration,
which is an **online** service). Importing any module here does not render or require project data; `tests/` checks that.

## Stages and caches (what a small change costs)

| stage | output in `<workdir>` | cache identity | redone when |
|---|---|---|---|
| 1 shots | `seg_<i>_<in>_<dur>_<mode>_<fp>.mkv` (3 encodes in parallel, `VLOG_PAR`) | shot settings, filters, encoder, source size/mtime | the shot or its source changed |
| 2–4 subtitles, layout | `subs.ass`, `layout.json` | — (seconds) | always |
| 5 body | `body_<fp>.mkv`, `vad_<fp>.json` | the list of shot files | a shot changed |
| 6 mix | `mix_<fp>.wav` (loudnorm, spike guard applied) | body, music, narration files, SFX cues, gates | sound-affecting change |
| 7 picture | `comp_<k>_<fp>.mkv` per shot | shot file, the ASS events / zooms / flashes / maps / title that touch its window, absolute start | only the shots a change touches |
| 8 mux | `out.mp4` + true-peak guard on the encoded AAC | — (seconds) | always |

A changed subtitle line re-renders one or two shots; a changed cut shifts every later shot's start, so their composites are redone
(about 3 min for a long episode). `COMPOSITE=full` renders stage 7 in one pass over the body instead and writes
`replay_recipe.json` for `render_p.py --replay-composite recipe.json out.mp4` (same output, for A/B checks).
Old caches are migrated to the new names once; renaming a source file or changing `renderer_config.VERSION` invalidates them on purpose.

Progress board (optional): `slack_board.py` (also in this folder) is a hook for an optional notifier you provide. If a module `render_progress` with an `open_board(title, items)` function is importable (from the Python path or the folder named by `RENDER_PROGRESS_DIR`), a render reports its progress through it (when to show anything is up to that module): shots encoded (stage 1), then shots composited (stage 7), then done after the mux. Without such a module, with `RENDER_BOARD=off`, and for `--dump-lines` / `ASS_ONLY=1` runs, every board call does nothing and the render is unchanged.

## EDL keys

`source_dir`, `index_csv` (`<i>,<path>` rows), `assets_dir` (music, `ding.wav`, `whoosh.wav`), `clip_subs` (clip-relative transcript with
word times), `sub_fixes`, `sentence_fixes`, `drop_lines`, `translations` (zh → [en, ja]), `retime` / `retime_clip` / `time_fixes`
(measured subtitle corrections), `voice` (edge-tts voice), `episode_title` {main, sub}, `intro` {zh, en, hook, vertical, tag, small}
(cover-layout title, OPEN-04), `cold_open_len`, `music`, `denoise_soft`, `route` (stop names) + `route_modes` (TRN-05: one of
plane / train / ferry / bus / car / walk per leg, or any other mode `route_map.MODE` knows (shinkansen, tram, local, red_train,
flight, jet), which the strip shows with the nearest icon it has; a missing or unknown one does not stop the render: that leg is drawn as a
plain line without a vehicle icon, the log prints `NOTE TRN-05: …` and the manifest lists it under `effects.trn05_plain_legs`), `map` {route, modes, legs[{k, at, offset}]},
`end_card`, and per chapter `title`, `subtitle`, `place`, `place_at`, `stop`, `info` + `info_at`, `notes[{at, in, offset, lines, dur}]`,
`vo[]`, `segments[{i, in, dur, mode: talk|ambient|mute, vol, src (blurred working copy), beauty, stab, dn, nomusic, overlay{img,t,d,h,pos}, snap}]`.
`story.json` next to the EDL folder adds `cold_open`, `climax`, `holds`, `quotes`, `ending`; `series_plan.json` adds the series
label and the unified ending (teaser 8–12 s, default 10, clamped with a log line).

Project data tables (never in this repository; `VLOG_PROJECT/work/`, or the same keys in the EDL): `place_jp.json` / EDL `place_jp`
(chapter place → [local spelling, city|spot]), `map_tables.json` / EDL `map_ll` `map_jp` `map_via` `map_seas` `map_far`
(coordinates, local spellings, coast-hugging waypoints, sea labels, far-away stops), `romanization.json` / EDL `romaji`,
`系列总表.csv`, `edl_paths.json`, `cover_text.json`, `questions.json`. Missing tables are empty: an unknown stop stops the map
with its name, an unknown place keeps its Chinese spelling as a spot label.

## Switches

Every switch used is written to `render_manifest.json` → `effects` (REV-05), with the number of zoom windows and the strips that shared the screen
with a place label. Defaults follow the rules named: `NO_FLASH` (TRN-04 flash at a change of place), `NO_QUOTES` (QUOTE-01 pop-ups
for lines listed in `quotes`), `NO_MAP` (route-map insets), `NO_ZOOM` (ZOOM-01), `NO_BEAUTY` (BEAUTY-01), `NO_STAB` (STAB-01),
`NO_GRADE` (GRADE-01), `PLACE_STYLE=pin` (pin-style label), `CARD=B` (light card variant), `ASS_ONLY=1` (layout / subtitle check
without encoding), `COMPOSITE=full`, `VLOG_PAR` (parallel encodes, default 3), `VLOG_ENCODER`.
Environment: `VLOG_PROJECT` (project root, default cwd), `VLOG_TOOLS`, `VLOG_FONT_DIR`, `VLOG_LAND` (Natural Earth land GeoJSON for
`check_routes.py` and the maps), `VLOG_FFMPEG_DIR`, `VLOG_PROGRESS_DIR` (default `<workdir>/progress`; `--task NAME` writes the
`.json` / `.progress` pair a local progress monitor can read).

## Behaviour worth knowing

- Do not stop or interrupt a render you did not start for this task (another episode, another session's render): it is
  someone's work in progress, and the work-directory lock exists so two renders never write the same files. Wait, or use another work directory.
- What stops a render, before any encoding: the work directory in use by another render, frames that cannot be counted
  (SUB-06), and CUT-03. Later, a route-map stop without coordinates stops it with the stop's name (`route_map.py`).
  Nothing else does; the checks after the render are instruments, not gates (`references/qa.md`).
- CUT-03: a talk cut that still crosses a clause after sentence snapping stops the render with the list. A segment with
  `"cut_ok": "<reason>"` is exempt at both ends: every clause its in point or its out point crosses is let through (the waiver
  covers that segment's cuts, not one chosen cut). The log prints `CUT-03 waived seg …` and the manifest lists it under `effects.cut_ok`. The CUT-05 breath
  (1.2 s after the last word) is shortened, with a log line, when the next clause starts sooner, so it never re-crosses one.
- Place label: 3.5 s (min 3.0), on the arrival shot (`place_at`), timed to the scene's first talk line within 6 s of it (TRN-03).
  The progress strip (0.6–2.6 s into the scene) may share the screen with the label (different corners; recorded as
  `strips_shared_with_label` in the manifest); only a subtitle under it drops it.
- SUB-01/06/07, AUD-10, the silent-track fix, SUB-06 real-length timing and the evidence exports are unchanged from the rule texts.
- Sound effects it adds (AUD-06, all in `sfx_cues.json`): one `ding.wav` per chapter on its first card, a `whoosh.wav` on each
  place-change flash and on the title, the opening ding when there is no cover-layout title.
- `check_vad.py` (CUT-09) is not called by the renderer; run it on the EDL when you want the list of cuts to listen to
  (it exits 0; `--strict` exits 1 on any listed cut). `--fix` writes a `.bak_vadfix_*` copy first.
- `../check_sync.py <final video> <subs.ass>` is the per-minute sync check on the finished file (SUB-07).

## QA exports

A render creates a new `qa_*` directory under its work directory: `render.log`, `cuts.json`, actual `timeline.json`, scheduled
`facts.json`, `sfx_cues.json`, `flashes.json`, the effective EDL, final ASS/SRT and `render_manifest.json` (video hash, renderer
hash and version, skill commit, switches). Pass the ASS to `qa_report.py`; missing evidence is not synthesized. `ASS_ONLY` or an
interrupted render does not produce a complete manifest.

For a narrow revision with an intact saved composite, `render_p.py --replay-composite recipe.json new.mp4 [--progress task.progress]` reuses the cached body and explicitly supplied filter graph without rebuilding shots, captions or automatic effects. The private recipe has `duration`, ordered `inputs` (`path`, `sha256`, optional FFmpeg input `options`), `filter` (`path`, `sha256`), and `dependencies` (hashes of external files referenced by the graph, including ASS). The graph must expose `[vout]` and `[aout]`. Existing outputs and changed inputs are rejected. Post-processing is not added automatically: any retained audio processing belongs in the saved graph. The adjacent `.replay.json` records the recipe, command, source commit and output hash; it does not certify historical editing decisions. Run the normal QA checks on the resulting file and its actual sidecars.

TRN-05 icons: a rough icon of the vehicle kind is all that is wanted, no operator / model text. The progress strip accepts every mode `route_map.MODE` knows: shinkansen, tram, local and red_train use the train icon (red_train in red), flight the plane, jet its own jet icon; `qa_report.py` runs `check_routes.py` on the map's land legs (row 24); route_map fonts use VLOG_FONT_DIR and system CJK fallbacks.
