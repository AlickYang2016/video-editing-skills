# video-editing-skills

Skills and scripts that let an AI coding agent (Claude Code, Codex) take a video from raw material to a review-ready cut. The rules were distilled from real review rounds: a correction that came up more than once became a rule, written as a default practice plus the reason behind it, so the agent can judge the cases the rule did not foresee.

The skill texts are in Chinese. A short [Chinese introduction](#中文简介) is below.

| Folder | For | What is inside |
|---|---|---|
| [`travel-vlog/`](travel-vlog/) | Travel vlogs cut from local footage | The skill (`SKILL.md` and references on story, cutting, subtitles, audio, layout, QA, publishing package), a Python renderer built on FFmpeg, QA scripts, templates, and a test suite |
| [`narrated-explainer/`](narrated-explainer/) | Narrated history and science explainers: a written script, synthesized narration, frames drawn in code (maps, archive photos, name cards, subtitles) | The skill and its references (script writing, narration and pronunciation, pictures and maps, music, review rounds, covers and publishing, rendering), plus four helper scripts for checking narration audio and sizing parallel renders |

## Using a skill

Copy a skill folder into your agent's skills directory (for Claude Code: `~/.claude/skills/`) and ask for the kind of video it covers. `travel-vlog/install.ps1` does the copy on Windows. Requirements are listed in each folder's README; FFmpeg and Python 3.12 cover most of it.

Two of the scripts can also be run on their own. The commands below start from the repository root.

## How the two scripts work

```mermaid
flowchart TD
    subgraph vlog["travel-vlog: qa_report.py"]
        plan["EDL, final ASS subtitles, optional sidecar files"] --> report["Report.execute"]
        film["Finished video"] --> media["Report.media: ffprobe, ffmpeg full decode, ebur128"]
        report --> media
        report --> checks["Check scripts: check_reuse, check_purpose, check_speech, check_timing, check_place_gps, check_overlap, check_pace, check_routes, check_vad, check_sync, pace_profile, bed_gap"]
        checks --> evidence[("Evidence folder: JSON results of the checks")]
        checks --> rows["29 report rows: BROKEN, NOTE, NOT_CHECKED, manual, PASS"]
        media --> technical["technical_notes: stream lengths, decode, loudness, true peak"]
        technical --> rows
        rows --> result["Markdown report; exit 1 only if a row is BROKEN"]
        result --> listen["Separate weighted listening review by Astra or a human"]
    end

    subgraph explainer["narrated-explainer: render_speed.py"]
        load["cpu_busy and ram_gb: free cores and RAM"] --> workers["workers: number of processes"]
        workers --> parallel["run_parallel: results in job order"]
        parallel -->|"a process died: half the processes, unfinished jobs only"| parallel
        cache[("Encoder cache in the temp folder")] -->|"complete and at most 7 days old"| encoder["encoder: name of the encoder to use"]
        cache -->|"missing, old or damaged"| probe["test_encoders: one-second test per hardware encoder"]
        probe --> encoder
        probe -->|"replaced in one step"| cache
    end
```

### Listening and publishing

Have Astra listen independently or have a person listen to the actual mix. One review is enough. Score phrasing and breaths (35), pronunciation (30), intonation (15), human delivery (10), tone (5) and synthetic artifacts (5). Use the [vlog](travel-vlog/travel-vlog-editor/references/qa.md#语音听审) or [narration](narrated-explainer/SKILL.md#语音听审) rubric. The initial target is 80/100 with no confirmed critical error. Recheck affected lines and transitions after fixes. A transcript or a clean report alone cannot establish that the speech sounds natural.

Creators can publish their own work. An assistant can submit on their behalf within an explicit agreement covering a single item, a batch or ongoing work. Preparing a package alone does not grant that permission.

### `qa_report.py`: check a finished vlog

```text
python -X utf8 travel-vlog/travel-vlog-editor/scripts/qa_report.py edl.json --ass subs.ass --video final.mp4 -o qa.md
```

It needs `ffprobe` and `ffmpeg` on `PATH`. It reads the film and the plan; it does not render, repair or change them. `facts.json`, `words.json`, `places.json`, `captions.json`, `render.log` and the other sidecar files are looked for beside the ASS file unless you name them (`--help` lists the options). `--skip-decode` leaves out the full decode and the loudness measurement.

| Outcome | Meaning |
|---|---|
| `BROKEN` | Fix before delivery. The only outcome that makes the script exit 1 |
| `NOTE` | Something for the editor to read and judge |
| `NOT_CHECKED` | An input was missing, a check could not run, or a measurement was unusable (for example `NaN` or `N/A`). Not a failure, and not a pass |
| `人工抽查` | Check the footage directly. For speech, either a person or an independent Astra reviewer can listen to the actual mix. |
| `PASS` | The automatic check ran and found nothing |

**Exit 0 means that nothing checked was found broken. It does not mean that everything was checked**; the first line of the report says how many rows were not.

The technical limits are a stream length difference of at most 0.1 s, loudness of -16 LUFS ± 1, and a true peak of at most -1 dBTP.

The report and its evidence folder (`qa.evidence` for `qa.md`) are never overwritten: use a new name for each run. Both contain full local file paths and text from the subtitles, so read them through before sharing them.

### `render_speed.py`: size a parallel render

```text
python -X utf8 narrated-explainer/scripts/render_speed.py --size 1920x1080
python -X utf8 narrated-explainer/scripts/render_speed.py --selftest
```

The first command prints how many drawing processes fit on this PC right now and which encoder works (`--refresh` tests the encoders again). The second does a small parallel run. It uses the standard library only; FFmpeg is needed for the encoder test alone.

From a render script:

```python
import render_speed as rs

frames = rs.run_parallel(draw_shot, shots, per_worker_gb=1.5)   # 1.5 GB: measured for one drawing process
enc = rs.encoder(size="1920x1080")
```

- `draw_shot` must be a top-level function of an importable module, and the script needs `if __name__ == "__main__":`. Write each result to its own file.
- If the load, the free RAM or your RAM estimate is unusable, that limit allows one process. Where free RAM cannot be read (macOS, for example), pass `workers_n` to `run_parallel` to choose the number yourself.
- On Windows a pool never gets more than 61 processes, which is Python's own limit there.
- The encoder answer is remembered for a week, including "no hardware encoder works". Use `--refresh` after installing FFmpeg or a new graphics driver.
- The number of hardware encodes that can run at once depends on the graphics card; this script does not work it out.
- The command prints the computer's name, and the cache file `render_speed_encoders.json` in the system temp folder contains it. Remove it before posting either one.

## Tests

These two files need only the Python standard library. System load, encoders and FFmpeg are replaced by stand-ins, so nothing is rendered and no network is used:

```text
python -X utf8 -m unittest discover -s travel-vlog/tests -p "test_technical_edges.py" -v
python -X utf8 -m unittest discover -s narrated-explainer/tests -p "test_render_speed.py" -v
```

`travel-vlog/tests/test_qa_report.py` tests the whole report. It needs the complete `travel-vlog/` folder and Pillow:

```text
python -X utf8 -m unittest discover -s travel-vlog/tests -p "test_qa_report.py" -v
```

The tests do not show that a particular film is good, or that a hardware encoder works on your PC.

## What this is not

- Not a product. These are working rules, published as they stand; the creator has the final word and need not repeat a passed listening review.
- No footage, music, fonts or finished videos are included, and the film-specific renderers of individual explainer films are not part of this repository.
- This is a cleaned snapshot of private working repositories, refreshed from time to time.

## 中文简介

这里是两套让 AI 助手剪视频的 skill：旅行 vlog（本地素材剪成可审的成片，带双语地名条和字幕），和口播讲解片（写好的文稿、合成配音、代码逐帧画出地图和老照片）。规则都来自真实的审片：同一个问题被指出不止一次，就写成一条「默认做法 + 原因」。不含任何素材、音乐和成片。

两个脚本可以单独用：`qa_report.py` 检查成片并写出报告，`render_speed.py` 按电脑当前的空闲核心和内存决定开几个绘图进程、用哪个编码器。注意 `qa_report.py` 的退出码 0 只表示「查了的项里没发现坏了的」，不表示「全都查过了」；读数无效的项记为「没查」，不算通过。

## License

MIT, see [LICENSE](LICENSE).
