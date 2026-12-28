# Travel Vlog Editor / 旅行 Vlog 剪辑技能

A skill for Claude Code and Codex that turns a creator's local travel footage into review-ready episodes: Bilibili-length cuts that keep the creator's own voice whole, subtitles that follow the voice, bilingual place labels on the right shots, information cards, route maps, covers, post text for Bilibili and Xiaohongshu, and danmaku review after publishing. The skill text is written in Chinese.

> 中文简介：一个给 Claude Code / Codex 用的技能，把本地旅行素材剪成可以审片的成片：保留创作者完整的原声、字幕跟着声音走、双语地名条出在真正到达的镜头上、信息卡和路线图、封面，以及 B 站和小红书的发布文案。附带渲染器、自动检查脚本和测试。规则以「默认做法 + 原因」写成，只有四条不能变：原片只读、代为发布或发送须有明确授权、保护隐私、核实事实。

## How the rules are organised

[`travel-vlog-editor/SKILL.md`](travel-vlog-editor/SKILL.md) is the entry point, written in three tiers:

1. **What the creator wants from a film** (§二): eight purposes; every other rule serves these.
2. **The few absolutes** (§三): original footage is read-only; explicit authorization to publish or send on the creator's behalf; privacy; verified facts.
3. **Defaults with reasons** (§四 problems that came up repeatedly in review, such as no specific dates on screen in travel vlogs; §五 everything else): the editor follows them unless they do not fit the episode, and says in the delivery note which one was not followed and why.

Numbers are either the creator's own choices or measured references to compare against (§六). The check scripts report three outcomes, **broken / note / not checked**; only "broken" fails (§七). §八 explains how to adapt the skill to your own series.

## Review and publication

```mermaid
flowchart TD
    A["Local footage and edit plan"] --> B["Render a versioned cut"]
    B --> C["qa_report.py and technical checks"]
    C -->|"Broken"| B
    C -->|"Review findings"| D{"Weighted review of this cut by independent Astra or a human"}
    D -->|"Missing evidence"| U["Unverified. Listen to the current audio."]
    U --> D
    D -->|"Below 80 or confirmed critical error"| R["Repair affected passages and recheck in context"]
    R --> B
    D -->|"At least 80 and no critical errors, or no speech"| E["Complete full picture, sound and editorial review"]
    E -->|"Revise"| B
    E -->|"Ready"| F["Deliver for the creator's final review"]
    B -.-> G["Creator decides whether to post without AI approval"]
    F -->|"Final cut and explicit publishing authorization"| H["Assistant posts within scope and checks the result"]
```

Either Astra independently listens to the current export or a human does. Score each item from 1 to 5. Phrasing and breaths carry 35 points, pronunciation 30, intonation 15, human delivery 10, tone 5 and freedom from synthetic artifacts 5. A plain default tone can earn full marks. Weight speech segments by duration. Minor flaws can pass if the unrounded score meets the initial target of 80/100. Repair confirmed misreadings and cuts that obscure meaning even at high scores. The creator need not listen again. Record timecoded evidence in the [listening checklist](travel-vlog-editor/references/qa.md#语音听审), which starts unverified. The scripts do not contact Astra or publish.

创作者自行决定投稿，无需向 AI 申请。助手按已有明确委托或长期授权直接办，不重复请示。代为发布或发送要确认已有授权覆盖该动作。语音听审、整片终审和代发授权分别记录。

## What is in this folder

- `travel-vlog-editor/SKILL.md`: the skill entry point.
- `travel-vlog-editor/references/`: the handbook behind each part (story, shot choice, cutting, audio, series style, layout, intake, checks, who edits and reviews, Bilibili upload, project file formats, tools).
- `travel-vlog-editor/scripts/`: the renderer (`project_renderer/`), check scripts, `qa_report.py`, cover and danmaku helpers. `slack_board.py` is a hook for an optional render-progress notifier you provide; without one, renders run unchanged.
- `travel-vlog-editor/templates/`: `project-AGENTS.md` (copy it into each project as both AGENTS.md and CLAUDE.md) and `roles.json` to copy into each project. A project file holds that series' own decisions and may override the skill's defaults.
- `tests/`: unit tests and a local render smoke test (synthetic data, no real footage).

The folder holds instructions, scripts, synthetic examples and tests only. Footage, transcripts, music, fonts, credentials and rendered files belong in your local project folders.

## Requirements

- Python 3.12 with Pillow and numpy (enough for the checks, the QA report and the tests).
- For rendering: FFmpeg/FFprobe with libass and vidstab, locally installed fonts, and the optional packages listed in [`requirements.txt`](requirements.txt) (OpenCV, faster-whisper, pyJianYingDraft, edge-tts). NVENC is the renderer's default encoder; GPU use is optional elsewhere.
- The scripts never download models, fonts or assets on their own.

## Install

On Windows:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

This mirrors `travel-vlog-editor/` into `~/.claude/skills/` and `~/.codex/skills/` (same copy for both), keeps each copy's `local/` folder, and checks the installed copies match the source. On other systems, copy the `travel-vlog-editor/` folder into your agent's skills directory.

## Tests

From this folder:

```powershell
py -3.12 -X utf8 -m unittest discover -s tests
```

Pillow and numpy are required; some tests skip without FFmpeg or fonts. For a local render smoke test (FFmpeg with libass, Pillow and fonts), see `tests/smoke_render.py`; it needs no real footage.
