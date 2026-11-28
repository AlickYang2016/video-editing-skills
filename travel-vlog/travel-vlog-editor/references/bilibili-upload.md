# Bilibili upload

How an episode goes onto Bilibili as a draft. One thing here is absolute (SKILL.md §三): **the upload is
saved as a draft, and it is submitted only after the creator's explicit go-ahead for that episode.** The
creator reviews each episode before it goes out. Preparing materials is not permission to publish.
Everything else is a checklist that has worked; adjust it when the page or the creator's wishes change.
Account facts (collections, earlier versions and their plays) live in project state.

## Workflow
Uploading as a draft is part of the workflow.
1. **Files.** Put the final Bilibili cut, both covers and the text (title, tags, description, chapters) in
   one folder named after the episode (a "to publish" folder the creator chooses), so the creator can also
   upload by hand without searching.
2. **Browser.** Work in a browser where the creator is already logged in (for example through a browser
   extension the agent can drive). Say which browser / machine the tab is on. If the creator already
   started an upload in another tab, use that tab rather than starting a second upload. If not logged in,
   the creator logs in personally (QR code in the Bilibili app); passwords are never typed by the agent.
3. **Video and covers.** Browser automation tools often cap file uploads at a small size, so large files
   (the video) may need an optional uploader you provide, or the creator picks the file in the page's own
   file dialog. Things that tend to be fiddly on the Bilibili page: which file input to use, the cover
   dialog, tags, the description editor, chapters.
4. **Form.** Fill from the publication package and check each field after typing (a click that scrolls
   the page can send text into the wrong box). The remaining fields appear only after the video is chosen;
   check the page's real limits there.
5. **Draft.** Save as draft, reopen it and check every field (drafts keep only some fields). Show the
   creator the filled draft (screenshots) with the rest of the delivery.
6. **Submit** only after the creator's go-ahead: reopen the draft, re-check, submit. One draft per episode;
   if a duplicate appears, ask the creator before deleting it.
7. **After submit.** When the video passes review: put it into its collection section (chosen in the
   collection manager, not on the upload page), write the pinned first comment, update the previous
   episode's pinned comment with this link, and record the BV id and publish time in the series registry.

## Fields
| Field | What has worked |
|---|---|
| Video | The final Bilibili cut. |
| Cover | 16:9 and 4:3, each into its own slot in the cover dialog (a single upload is cropped into both and cuts the text). Short cover text, about 8 characters, not repeating the title. |
| Title | The formula below; within the page limit (about 80 characters). |
| Type | 自制 (original). |
| Section | 生活 › 出行 (section id 250), unless the creator decides otherwise. |
| Activity topic | A current official travel activity when one fits (it takes one of the tag slots). |
| Tags | A few series tags plus the places and sights in the cut, within the page limit (about 10); pattern: 旅行vlog + 国家 + 地区 + 片中出现的景点和交通. Type them one at a time with a short pause; tags typed during the page's check are silently dropped. |
| Description | One-line hook, verified visitor info, series note. AI-voice disclosure as the platform requires; no placeholders, no specific dates. |
| Chapters (分段) | In 「更多设置」 → 「编辑章节」, not as a timeline in the description, regenerated from the final file; leave 「播放器默认展示章节」 unticked. The button only works once transcoding ends or on the edit page after submit. |
| Creator declaration | The option the creator chose for the channel, kept in project state (for example 「内容无需标注」 plus the optional 「内容为自制：未经作者允许，禁止转载」). Not changed without the creator; if the platform's rules change, say so. |
| Schedule | A suggestion: an evening slot (e.g. Fri/Sat 19:00–21:00), an episode every few days. The creator decides. |
| Collection | The series collection; collections, not multi-part (分P). |
| Reposting | Not allowed. |
| Subtitles (字幕) | No CC subtitles on top of burned-in ones: many players switch CC on and the two sets overlap. Keep the SRTs locally for reuse. |
| Dynamic (动态) | The companion dynamic with one hook line and the cover, when the page offers it. |
| First comment | After publishing: practical info (transport, passes, fares), links to the previous and next episode. |
| A/B test | If offered, the two prepared covers (and two titles). |

## Title formula
`<the most striking thing in the episode> ｜ <series> EPxx <places> ｜ <country> vlog`

- Used for new uploads in every series; titles already published stay as they are.
- Hook first: mobile feeds show only about the first 20 characters. End with `｜<country>vlog` (a region
  such as 欧洲vlog when the episode spans countries). Place names in their Chinese forms, matching the
  subtitles; two-digit EP numbers; （完结） after the places on the last episode. No dates; Arabic numerals
  for years.
- **What the title, cover text and first description line promise is in the video** (a fact, SKILL.md §三).
  The hook comes from the creator's real experience in the cut. Example: "悬崖上的灯塔，我爬到了塔顶" is
  wrong when nobody climbed the tower and there is no footage of it; "走40分钟海边栈道，看到了丙岛灯塔" is in
  the cut and works. A misleading hook draws angry comments even when it gets clicks.

## Description template
```
<hook sentence>. <series> 第 N 集 / 共 M 集：<one-line route>.
上一集：<title or BV id>　下一集：<title or BV id, or 关注后更新提醒>

<useful verified visitor info>

系列合集：<series> EP01–EPxx
```

## Collections and re-cuts
- Each episode is its own submission with its own title, cover and plays; a collection links them
  (multi-part submissions get little recommendation). Prefer a new section (小节, up to 10 per collection)
  in an existing matching collection over a new collection; the account's mapping lives in
  `publication.json`. The collection's "space anti-flood" option keeps one series from filling the profile.
- A re-cut of a published video is a new submission with a clearly different title and cover and
  "重剪完整版" in the description; the old one stays unless the creator decides otherwise. Ask before hiding it.

## Series continuity
- A **series registry** in project state (`project-schema.md`) keeps, per episode: series, EP number,
  places, viewer-facing name, internal work code, duration, title, collection › section, teaser text. The
  opener, teaser, cover, file name, title and collection come from it, so changing the registry first
  keeps them in step.
- EP numbers run continuously inside a series in travel order (a multi-city trip is one series). Internal
  work codes stay out of sight. Fix EP numbers once every episode's length is settled, since splitting an
  episode shifts later numbers.
- One series at a time, in EP order, so each teaser's next episode really follows; the shortest complete
  series first. A finale's pinned comment links the next series' first episode; an older version of a
  re-cut points to the new collection.

## Before asking for the go-ahead (PUB-01..10)
A checklist for the publication package; whoever reviews (`roles.md`) can run through it.
- **PUB-01** Title follows the formula, fits the page, every claim is in the cut.
- **PUB-02** Tags within the page limit, all places really shown.
- **PUB-03** Description: hook, verified info, series note; AI-voice disclosure as the platform requires, no placeholders or
  dates. Chapters regenerated from the final file, the last inside the measured duration.
- **PUB-04** Both covers next to the episode; cover text short, not repeating the title, legible and level.
- **PUB-05** EP number the same in opener, teaser, cover tag, file name, title and collection section.
- **PUB-06** Creator declaration as recorded in project state; nothing else ticked or unticked silently.
- **PUB-07** SRTs for each burned-in language kept locally and matching the burned-in lines; no CC on top.
- **PUB-08** Saved as a draft, a screenshot of the filled draft in the delivery; nothing submitted.
- **PUB-09** After the creator's go-ahead: pinned comment, previous episode's comment updated, registry
  marked published with the BV id.
- **PUB-10** (optional) Later, when the creator wants it: click-through rate, average view duration,
  retention and the danmaku curve (`danmaku_curve.py`) into the project notes; a drop at a known segment
  can become a suggestion. No fixed hours or days.

UPL-01..09 (the agent upload procedure) are folded into the Workflow above: UPL-01/02 browser and tab,
UPL-03 login, UPL-04 files, UPL-05 form, UPL-06 covers, UPL-07 draft, UPL-08 submit, UPL-09 after submit.
