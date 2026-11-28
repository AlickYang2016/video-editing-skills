# video-editing-skills

Skills and scripts that let an AI coding agent (Claude Code, Codex) take a video from raw material to a review-ready cut. The rules were distilled from real review rounds: a correction that came up more than once became a rule, written as a default practice plus the reason behind it, so the agent can judge the cases the rule did not foresee.

The skill texts are in Chinese.

| Folder | For | What is inside |
|---|---|---|
| [`travel-vlog/`](travel-vlog/) | Travel vlogs cut from local footage | The skill (`SKILL.md` and references on story, cutting, subtitles, audio, layout, QA, publishing package), a Python renderer built on FFmpeg, QA scripts, templates, and a test suite |
| [`narrated-explainer/`](narrated-explainer/) | Narrated history and science explainers: a written script, synthesized narration, frames drawn in code (maps, archive photos, name cards, subtitles) | The skill and its references (script writing, narration and pronunciation, pictures and maps, music, review rounds, covers and publishing, rendering), plus four helper scripts for checking narration audio and sizing parallel renders |

## Using a skill

Copy a skill folder into your agent's skills directory (for Claude Code: `~/.claude/skills/`) and ask for the kind of video it covers. `travel-vlog/install.ps1` does the copy on Windows. Requirements are listed in each folder's README; FFmpeg and Python 3.12 cover most of it.

## What this is not

- Not a product. These are working rules, published as they stand; they assume a creator who reviews every version and has the final word.
- No footage, music, fonts or finished videos are included, and the film-specific renderers of individual explainer films are not part of this repository.
- This is a cleaned snapshot of private working repositories, refreshed from time to time.

## 中文简介

这里是两套让 AI 助手剪视频的 skill：旅行 vlog（本地素材剪成可审的成片，带双语地名条和字幕），和口播讲解片（写好的文稿、合成配音、代码逐帧画出地图和老照片）。规则都来自真实的审片：同一个问题被指出不止一次，就写成一条「默认做法 + 原因」。不含任何素材、音乐和成片。

## License

MIT, see [LICENSE](LICENSE).
