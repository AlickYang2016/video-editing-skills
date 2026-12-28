# Checks before delivery

What the check tools find, what each finding means, and what needs separate review. The tools are instruments, not gates (SKILL.md §七); what follows are defaults with reasons, read the way SKILL.md §六 says.

## Running the report

```
python -X utf8 scripts/qa_report.py <edl.json> --ass <subs.ass> --video <final.mp4> -o qa_report.md
    [--facts --words --places --captions --cuts --onsets --coords --timeline --srt --render-log] [--skip-decode]
```

It runs every check script on the delivered version, decodes the whole file once, and writes `qa_report.md` plus a `.evidence/` folder with each script's JSON. Inputs default to the files beside the ASS (the renderer's `qa_*` folder holds all of them). It never renders, fixes or overwrites anything. Put the report in the delivery package; the delivery note quotes what matters from it.

## Three outcomes

Every row of the report ends as one of these (the same words as SKILL.md §七):

- **BROKEN** — fix before delivery. The only outcome that makes `qa_report.py` exit 1. Exit 0 therefore means "nothing found broken among what was checked", not "everything was checked"; the report's first line says so and gives the number of NOT_CHECKED rows.
- **NOTE** — read it and decide. If you leave it as it is, say so in one line in the delivery note.
- **NOT_CHECKED** — an input or the data was missing, or a check could not run. Write that it was not checked; it is never a failure.

Two more labels appear in the table: `人工抽查` (review outside the script, with sample times) and `PASS` (the check ran and found nothing). When a row has several, the heaviest shows: BROKEN > NOTE > NOT_CHECKED > 人工抽查 > PASS.

The check scripts follow the same split: each exits 1 only for a broken finding and 0 otherwise; `--strict` brings back the old "any finding exits 1" where that is useful (a batch rerun, a regression check). Usage lines are in `tools.md`.

## What counts as broken, and why

Each of these is either a broken file or exactly what the creator has complained about, more than once.

| Broken when | Found by | Why |
|---|---|---|
| The file to check is missing, ffprobe cannot read it, or it lacks a video or an audio stream | row 29 (ffprobe) | There is no film to review, or a broken one; a report that exits 0 on it would pass a broken file. |
| The file does not decode cleanly | `qa_report.py` row 29 (full decode with errors fatal) | A file that fails to decode cannot be reviewed or uploaded. |
| Audio and video lengths differ by more than 0.1 s (AUD-10) | row 29 (ffprobe) | The tail drifts out of sync; review has caught audio and picture out of step. |
| Integrated loudness outside −16 ± 1 LUFS, or true peak above −1 dBTP, measured on the encoded AAC | row 29 (ebur128) | Platforms renormalise a loud file and a hot peak clips; a quiet one sounds weak next to other videos. Repair a peak with `project_renderer/tp_fix.py` (audio-only pass) and measure again. |
| Subtitles drift later and later (`check_sync.py` `drift`) | row 20 | Subtitles lagging further behind the voice in the second half of a film were flagged in review as something to fix at once. |
| Two overlays' boxes intersect (`check_overlap.py`) | row 24 | The creator asked for this check and approved it. Overlays may share the screen, not the same spot. |
| A talk cut lands inside a sentence or a word | renderer CUT-03 (before encoding); `check_speech.py` `voice_at_cut` with `inside_word: true`, row 18 | The most frequent review complaint: a sentence cut off before it was finished. |
| A land leg of the route map (train, car, bus, walk) drawn across water (`check_routes.py`) | row 24 | A factual error on screen: a land journey cannot float across the sea, so the actual line must be confirmed. Add the intermediate stations as waypoints (`map_via`). Missing stop tables or land data: not checked. |
| A place label contradicted by GPS that exists (`check_place_gps.py` `too_far`, rows 4 / 15) or by what the creator says (`check_speech.py` `place_said_elsewhere`, row 16) | rows 4, 15, 16 | Labels shown too early or naming the wrong place (a station labelled as the old port) were repeated review findings. |

Everything else a tool finds is a note. A broken finding with a good reason to stay (a cut where the creator trails off into wind, a label the creator wants early) is still fixed or waived explicitly: CUT-03 takes `"cut_ok": "<reason>"` on the segment; anything else goes back to the creator with the reason.

## Notes: read, decide, mention

These come from defaults, most of them measured on five benchmark videos (three by one author: a narrow sample, `pacing-benchmarks.md`) or set by the assistant. They show where to look, not whether the film is good. The creator does not mind how often the progress strip and chapter titles appear, as long as they are not annoying; the same reasoning is applied here to the other counts.

- **Pace** (`check_pace.py`, `pace_profile.py`; rows 24, 25): scene changes longer than the transition default (4 s, 10 s for moving first-person shots), windows with nothing new (30 s by default), stretches without the creator (30 s by default), long immersive passages, first sustained speech late (reference about 20 s), shot lengths, own-voice and AI-narration shares. Compare with the benchmark column; a long stretch that holds attention is fine.
- **Shot tags** (`check_purpose.py`, row 23): long talk without a cutaway (12 s default), long establishing shots (4 s silent, 8 s with the creator speaking), repeated purpose and angle, low-rated shots without a reason. Missing `purpose`, `scene`, `angle`, `rating` or `promise` tags mean those shots were not checked, nothing more.
- **Cards and subtitles** (`check_timing.py`, `check_speech.py`; rows 13, 14, 17): a line ahead of the voice, a stretched line, a card before its subject is on screen or said, a fact question asked on camera without a card, or with the card more than about 1 s late (an unanswered on-camera question was a review complaint; a strong default, SKILL.md §四). From `check_pace.py` (row 24): cards on screen together, and one-line texts longer than the tool's 3 s default.
- **Cuts** (`check_speech.py` without `inside_word`, `check_vad.py`; rows 18, 19): the next word starts within 1.5 s of a cut (a short breath), and the acoustic list of cuts near voice activity. Voice activity cannot tell the creator's voice from harbour wind or a crowd, so the VAD list is something to listen to, not a verdict.
- **Reuse** (`check_reuse.py`, row 6): a source window used twice without `"reuse": true`. The same picture twice inside the opening minute is a problem; a shot from the opening that comes back later is fine (`footage-catalog.md` SEL-01).
- **Sound** (`bed_gap.py`, row 26; SFX sheet, row 3): music-only passages less than 8 dB under speech (benchmark default), a sound effect less than 10 dB under the creator's voice. Listen before changing the mix; what matters is a bed that jumps up startlingly or covers the voice.
- **Late place label** (`check_place_gps.py` `late`): the label is right but earlier footage was already there.
- **Title promise** (`check_pace.py` `promise_short` / `promise_early`): where the title is paid off; write one line in the delivery note on where that is.
- **Straight map legs** (`check_routes.py` `straight`, row 24): a land leg of about 40 km or more with no waypoints, which the map draws as one ruler-straight line (INFO-05). 40 km is a default set by the assistant, roughly where a straight line on the inset stops looking like a track. Add `map_via` points from real track data, or say in the delivery note that the line is straight in reality. The same still shows whether station names sit on top of each other; `route_map.py` moves them apart and leaves out a name that fits nowhere.
- **Transport** (TRN-05): a leg without a known mode is drawn as a plain line with no vehicle icon; the render log prints `NOTE TRN-05: …`, the manifest lists it under `effects.trn05_plain_legs`, and the report shows it once on row 24 (from the manifest, or from the log when the manifest does not record it). Name the leg in the delivery note.
- **Waived cuts** (CUT-03 `cut_ok`): `cut_ok` on a segment lets through that segment's cuts, its in point and its out point. Each waived crossing is listed once on row 5 (from the manifest's `effects.cut_ok`, or from the log when the manifest does not record it); each goes into the delivery note with its reason.
- **Evidence mismatch** (row 21): the video or the sidecars do not match `render_manifest.json`, so the report may be checking a different render.
- **Counts** (progress strips, chapter titles, cards per minute, sound effects per minute): recorded in the report's tables, no limit.

## Not checked

Missing `places.json`, `coords.csv`, `onsets.json`, `words.json`, `facts.json`, shot tags, GPS (`no_gps`, `unmapped`, `ambiguous`) or a manifest: the row says so. A place without GPS can still be confirmed by the picture (a sign in frame, `verified_shots` with a `note` in `places.json`, PLACE-04) or by what the creator says. Planning files (scene sheet, shot catalogue, SNR list, music and SFX sheets, `benchmarks/`) are tools for a complex episode; the report does not ask for them.

## What the renderer stops on

Only where going on would waste the render or produce a broken file: the work directory in use by another render, frames it cannot count, a talk cut inside a sentence (CUT-03, before any encoding; a segment's cuts can be waived with `"cut_ok": "<reason>"`). Details in `scripts/project_renderer/README.md`.

## 语音听审

默认可请 Astra 独立实听，也可人工实听，任选其一。听审通过后无需创作者再听。只在已授权的素材处理范围内给实听方当前导出的实际音频，保留现场声、混音和前后语境。先听再对稿，避免暗示结论。

每段实听后按六项分别打 **1–5 的整数分**。5 分自然或无妨，4 分有轻微瑕疵但不影响听感，3 分能察觉、仍能顺听，2 分明显干扰，1 分严重妨碍理解。同一现象只在最相关的一项扣分。

| 项目 | 权重 | 正常速度听什么 |
| --- | ---: | --- |
| 停顿与换气 | 35 | 意群之间留得出气口吗？句末能自然收住再起下一句吗？不硬加吸气声，也不按固定秒数切。 |
| 读音 | 30 | 结合语境核对轻声、多音字、人名和地名。合理变体不扣分。 |
| 语调 | 15 | 重音、升降和句尾符合句意吗？ |
| 像真人说话 | 10 | 整句是否连贯，像在讲给人听？ |
| 语气 | 5 | 默认平实、不突兀就给 5 分。无需表演或刻意加情绪。 |
| 反 AI 感 | 5 | 有没有其它机械复读、音色跳变或明显的拼接痕迹？ |

**计算。** 每项评分乘权重再除以 5，相加得到片段百分制得分。整版按有效人声片段时长加权，重叠时段只计一次，纯音乐或无人声段不计分。整片没有口播或对白时记「不适用」。例如，30 秒得 84，10 秒得 72，总分为 (30 × 84 + 10 × 72) ÷ 40 = 81。未取整总分达到 80 且无明确硬伤即可通过。权重和分数线是项目试用起点，可按实听反馈调整。

**怎么处理。** 轻微瑕疵可随片通过。低于分数线优先改最影响听感的句子。实听确认错读，或断词、截字导致意思不清，即使总分高也记原词和时码，局部修复后带上下文复听。没有听清、漏听或缺分记待听，补齐再判。抽听只说明所听范围。

`qa_report.py` 只给未验证的空表。另记成片 SHA-256、音轨来源、实听方和覆盖时码。记录各段评分、时长和实听依据。改动后按新导出复听。缺音频、错版、缺项或无实听依据都不能判通过。Claude/Opus 文本复核、转写、脚本和声学指标都不能代听。整片视听、其他质检、创作者终审和代发授权分别核实。

## What a person checks

The tools cannot do these; the report lists sample times for them.

- **Check the whole mix once** at normal speed (use headphones for a manual check). Listen for cut-off words, noise, music jumps, the live sounds the creator filmed on purpose (a train whistle, for example).
- **Privacy** (SKILL.md §三): names, accounts, faces, addresses, dates on screens; the companion rules in the project (`people.json`), with doubtful shots listed for the creator to check before publishing.
- **Subtitles at phone size**: the longest lines, the lines that moved up, proper nouns and odd-looking captions against the picture.
- **Facts** (SKILL.md §三): place names and local spellings with their sources; every claim in the title, cover and first description line is in the cut.
- **Contact sheets**: first frame of every place label, every card, the transitions; look for a label on the wrong shot or a card over a face.
- **No yellow text anywhere** (subtitles, titles, labels, cards, covers; yellow text was judged ugly in review) and **no specific dates on screen** (subtitles, narration, chapter titles, post copy; SKILL.md §四). Look at the contact sheet and both covers.
- **On a revision**: every review note has its change and time code, and nothing outside the notes changed (REV-01).

A contact sheet is not listening, ASR is not lip sync, and black-frame detection does not certify every frame. Say plainly what was not watched or heard.

## Technical habits that saved renders

- Render a short sample with the installed encoder, fonts and libass before a long export, and look at a few frames of it (map, card, place label, subtitle positions). Decode on the CPU (the hardware decoder gave green frames); GPU encoding is fine after a check.
- Measure loudness on the encoded AAC, not the filter target. A true-peak repair is an audio-only pass, measured again; never promote a failed limiter result.
- Cache identity includes script version, fonts and styles; validate a cached segment before reuse; never let two processes write the same file; keep sources and old exports. Do not load several GPU ASR models at once; checkpoint transcription.
- Record planned and measured duration (longest of format / video / audio). One two-frame difference came from a planned 4.7 s interval on a 4.64 s source, not a missing section: probe endpoints before rendering.
- Record the delivered file's SHA-256 in the delivery note, so a review and its findings point at one exact file.
- Review copies can go out with their limits stated; publishing is the creator's separate decision (SKILL.md §三).

## Report rows (reference)

What `qa_report.py` prints, row by row. The class is the worst outcome the row can reach.

| Row | Tag | What it looks at | Can be |
|---|---|---|---|
| 1 | AUD-04 | listening to noisy or unrecognised speech | 人工抽查 |
| 2 | AUD-05 | music kept, or changes auditioned | 人工抽查 |
| 3 | AUD-06 | sound effects against the creator's voice | NOTE |
| 4 | PLACE-01/02 | place label on a shot filmed there | BROKEN (`too_far`) |
| 5 | CUT-03 | the renderer's cut check ran; waived cuts | NOTE |
| 6 | SEL-01/02 | reused source windows | NOTE |
| 7 | OPEN-01 | cold open | 人工抽查 |
| 8 | CUT-05 | breath after a line | 人工抽查 (NOT_CHECKED without `cuts.json`) |
| 9 | AUD-07 | ambience under narration | 人工抽查 |
| 10 | PLACE-03 | narration waits for the arrival shot | 人工抽查 |
| 11 | OPEN-03/STORY-01/02 | what the creator names gets explained | 人工抽查 |
| 12 | REV-01 | revision changes only what was asked | 人工抽查 |
| 13 | SUB-01/02/03 | subtitle starts and lengths | NOTE |
| 14 | INFO-01 | cards wait for their subject | NOTE |
| 15 | PLACE-04/05 | picture-verified and late labels | BROKEN (`too_far`) |
| 16 | PLACE-06/07 | label agrees with what the creator says | BROKEN |
| 17 | INFO-03/04/05/07 | cards after the words; questions answered | NOTE |
| 18 | CUT-08/SUB-04/05/SEL-09 | words at the cut | BROKEN (`inside_word`) |
| 19 | CUT-09/10/TRN-04/REV-03/04/05 | VAD list, flashes | NOTE |
| 20 | SUB-06/07/08 | subtitle sync on the finished file | BROKEN (`drift`) |
| 21 | REV-02 | report and video belong to the same render | NOTE |
| 22 | SCN-01 | scene information, if written | 人工抽查 |
| 23 | SEL-06/07/08/11/12/SCN-04/CUT-06 | shot tags | NOTE |
| 24 | TRN-03/05/SCN-02/03/INFO-02/08/STORY-03 | overlay collisions; pace; transport; route-map land legs over water | BROKEN (collision, land leg over water) |
| 25 | OPEN-05/TALK-01/AUD-08/SCN-03/PACE-02 | pace profile against the benchmarks | NOTE |
| 26 | AUD-02 | music-only passages against speech | NOTE |
| 27 | CUT-07 | soft transitions declared in the plan | NOTE |
| 28 | PACE-01/03 | benchmark sources | 人工抽查 |
| 29 | AUD-10/响度/解码 | file present and readable, both streams, decode, stream lengths, loudness, true peak | BROKEN |

Row 21 only compares the files with the render manifest, and the summary line at the top of the report counts the rows. The sound-effect table is a record; there is no per-minute cap.

## Before publishing

The title, cover text and first description line promise only what the cut shows (SKILL.md §三). Series details that viewers notice: the EP number is the same in the opener, cover, file name and title; each next-episode teaser names the episode that really follows; the channel signature is on the last shot; no internal work code is visible. Both cover sizes exist. Upload steps are in `bilibili-upload.md`.
