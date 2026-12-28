# narrated-explainer

A Claude Code skill for making Chinese-language narrated explainer films (口播科普 / 历史讲解片): a written script, synthesised narration, frames drawn by code (maps, archive photos, name cards, formulas, subtitles), music, covers and a publishing package for Bilibili-style platforms.

The rules were distilled from the review notes of real productions. Each rule is a default practice with the reason behind it, so it can be adapted when a case does not fit.

**中文简介：** 这是一份给 Claude Code 用的 skill，整理了制作中文口播科普片、历史讲解片的完整做法：写文案、建读音表、合成旁白并量停顿和读音、用代码画地图和老照片画面、配乐混音、分镜头缓存并行渲染、交片自检、多轮审片、封面和发布。每条规则都写了原因。正文是中文。

## What it covers

- **Workflow order** — script first, then narration, then pictures, with creator approval for the script and preview, and a separate listening review of the narration, because a single changed word re-times every later shot.
- **Script writing** — openings and hooks, explaining why a person mattered, quotations, memes, honorifics, sensitive topics and legal allegations, and a checklist against "machine-written" narration (missing connectives, telegraphic sentences, unspoken contrasts, stacked hedges).
- **Narration and pronunciation** — pauses guided by phrasing, natural breaths between sentences, a pronunciation table for neutral tones and context-dependent readings, rate in characters per minute, and recognition and pitch tracks to flag potential errors for listening.
- **Pictures and maps** — archive photos used with restraint, on-screen text synchronised with the narration and legible on a phone, original names above transliterations, zoom-in sequences, watermark, complete base maps with real borders, drawn to the legal requirements of the platform's jurisdiction.
- **Music and sound** — matching mood, steady music-bed level, starting mix parameters.
- **Review rounds** — batching notes, short preview clips before full renders, verifying fixes at the exact spot that was flagged, independent sub-agent review before delivery.
- **Covers and publishing** — 16:9 and 4:3 covers, the publishing package, Bilibili upload-page specifics, chapters, and replacing the file of a published video while keeping bullet comments (danmaku) in sync.
- **Rendering** — the architecture of a code-drawn film (timeline from narration durations, declarative shot table, frame renderer, per-shot cache keyed by a hash of the shot spec plus an engine version, parallel rendering, final encode, automated checks), and habits for fast, observable renders.
- **Benchmarks** — measurements (speaking rate, pause frequency, music-to-voice level, shot length) comparing one film with popular explainer channels, given as reference values, not limits.

## Listening and release decisions

```mermaid
flowchart TD
    A["Approved script and recorded narration"] --> B["Run voice_gate.py on current clips"]
    B --> C{"Technical findings resolved?"}
    C -->|"No"| D["Fix or verify flagged clips in context"]
    D --> B
    C -->|"Yes"| E{"Weighted review of the current mix by a human or independent Astra"}
    E -->|"Missing evidence"| F["Listen to uncovered passages"]
    F --> E
    E -->|"Below 80 or confirmed critical error"| D
    E -->|"At least 80 and no critical errors"| G["Preview, production checks and creator final review"]
    G --> H["Creator decides when to post. An assistant needs explicit authority to publish"]
```

For the [listening review](SKILL.md#语音听审), have a human or an independent Astra reviewer listen to the current audio. Rate six dimensions from 1 to 5. Phrasing and breaths carry 35 points, pronunciation 30, intonation 15, human delivery 10, tone 5 and freedom from synthetic artifacts 5. A plain default tone can earn full marks. Weight segments by their duration and compare the unrounded score to the initial target of 80/100. Minor flaws can pass. Always repair confirmed misreadings and cuts that obscure meaning, then listen again in context. Record the version, listener, time ranges, scores and observations. A transcript or script cannot replace audio evidence. The creator need not listen again.

The creator can submit their own work without permission from an AI. Carry out explicit requests and standing instructions within scope without asking again. Publishing on behalf of the creator requires explicit authorisation covering that release.

## What is included

```
narrated-explainer/
├── SKILL.md                     entry point: scope, pipeline, hard limits, most frequent corrections
├── references/
│   ├── pipeline.md              architecture of the code-drawn film
│   ├── script-writing.md
│   ├── narration-and-pronunciation.md
│   ├── picture-and-maps.md
│   ├── music-and-sound.md
│   ├── review-rounds.md
│   ├── covers-and-publishing.md
│   ├── render-and-delivery.md
│   ├── de-ai-checklist.md
│   └── benchmarks.md
├── tests/
│   ├── test_render_speed.py
│   └── test_voice_gate.py
└── scripts/
    ├── voice_gate.py            technical checks: six counts per run (breath bursts, digital silence,
    │                            pauses off punctuation, punctuation without pause, misreadings, syllables to check by ear)
    ├── pause_map.py             where each pause in a clip falls, incl. a timestamp-drift-proof "prefix" mode
    ├── tone_check.py            per-character pitch to check the tone of a polyphonic character
    └── render_speed.py          stage timing, worker count from free cores and RAM, hardware-encoder probe
```

Every script prints its usage with `--help`.

`voice_gate.py` reports six technical counts. In JSON, `verdict` covers the technical checks only. The script always sets `listening_review` to `"not_assessed"`. Exit code 0 means no outstanding technical findings. Missing clips, an empty list, unresolved findings or skipped recognition return 1. Execution errors return 2. Record a verified exception as `clip_id<TAB>check<TAB>reason` in `gate_accept.tsv`. An empty reason never clears a finding.

Run the offline tests from this directory with `python -B -X utf8 -m unittest discover -s tests`. The report tests use simulated findings and require no audio files, models or paid services.

## What is not included

- The film-specific frame renderer, shot tables, map code and assets of any particular film. `references/pipeline.md` describes the architecture only; you write your own renderer.
- Speech synthesis code, voices or API keys. The notes mention Alibaba Cloud Model Studio (CosyVoice) and ElevenLabs as examples of TTS products that were used; keep your provider's key in an environment variable.
- Lists of third-party footage or music. You are responsible for the rights to any material you use; the skill asks you to record source, author and licence for every item.

## Requirements

- [Claude Code](https://docs.claude.com/en/docs/claude-code) (or any agent that reads `SKILL.md` skills) to use the skill itself.
- For the scripts:
  - Python 3.12+ (`render_speed.py` uses only the standard library; tested with 3.12 and 3.13).
  - `ffmpeg` on `PATH`.
  - `voice_gate.py`, `pause_map.py`, `tone_check.py`: `numpy`, `faster-whisper`; `voice_gate.py` also needs `pypinyin` and `jieba`. Whisper large-v3 runs on a CUDA GPU when available, otherwise Whisper medium runs on the CPU (much slower). Model weights download on first use.
- The checks target Mandarin narration; the pinyin comparison and tone checks do not apply to other languages.

## Status

The scripts were verified to start and print their usage; `render_speed.py --selftest` passes. `voice_gate.py` was calibrated on the narration of one film of ten-odd minutes; thresholds may need tuning for other voices or TTS products.
