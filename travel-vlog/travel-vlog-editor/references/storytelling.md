# Storytelling: opening, climax, cards, maps, revisions

How to turn a day of footage into an episode people watch to the end. What follows are defaults, each with
the reason it exists; read them the way SKILL.md says (§二 is what the creator wants, §三 the only absolutes,
§六 how to read numbers). Rule IDs (OPEN-01 …) are small tags the check scripts print, not statutes. Shot choice
and scene pacing are in `craft.md`; measured reference numbers in `pacing-benchmarks.md` (five videos, three by
the same author: a narrow sample, a comparison, not a pass mark).

## Opening

**Cold open (OPEN-01).** Open the first review cut with the creator's most gripping line or two, in their own
voice, over the real footage: a question, a number, a reversal, a reaction. List the candidates with time codes
in the delivery note so the creator can pick; creators often choose the line themselves (a triumphant "I did
it!", or a striking historical name as the opening line). If the creator drops it, the next version starts on
the first body shot. Use only lines heard clearly (two transcription passes agree, or you listened). Good
candidates: the climax itself, a reaction ("wait, this is a train station?"), a question the episode answers, a
scale shot; a generic drone shot with no person or question rarely works.
Never use a quarrel, a bad mood or any friction with a travel companion: that is a privacy matter
(SKILL.md §三). A companion's on-camera terms follow the latest note in the project (`work/people.json`).

**The first minute looks good and the creator is heard soon (OPEN-05, also covers OPEN-02).** The opening has to
pull viewers in, with plenty of the destination's best shots. So the opening uses sharp, steady shots worth
seeing (a blurred or shaky walking shot is replaced by a better shot of the same place, not kept as filler), and
the creator's voice arrives early. Reference: the benchmark channels start the body speech within about 20 s
(`pace_profile.py` `first_sustained_speech_s`); earlier episodes of the series took well over half a minute. If yours is far
later, look at whether the opening really drags.

**Title (OPEN-04).** The cover-layout title is an overlay of about 4.5 s on the first body shot (or the last
teaser shot), not a slot of its own; the shot keeps running and the creator's first line may start under it.
Layout and the `上集` line: `series-style.md`. If there is a spoken series greeting on tape, it can run under the
title.

**Highlights (optional).** A short montage without speech, on the beat. Each clip long enough to be read
(about 1.5 s or more; clips that are too short read as flashes, so give each a little more time), each from a
different scene. Including the climax shot as a flash-forward often works. Skip the montage when the cold open
already shows the payoff.

## One-sentence theme (logline)

A thinking tool: before cutting, write the one question the episode answers ("Can you walk around this
whole island in one day?"). The title, cold open, chapter order and ending question can all serve
it, and a segment that serves neither it nor the route is the first candidate to drop. `plan.json` may store
it as `{"logline": "...", "shots": [...]}`. Remember that an episode cut too hard feels thin: dropping is for
boring material, not for content.

## The passage the creator loves most

Find the passage the creator loves most, or the best one, and give it room: slower cutting, longer holds, a
complete musical phrase rather than a snippet, natural sound (crowd, water, fireworks) kept under or instead of
the music, and as little as possible on top of it (a card that is needed can come just before or after). Why:
the creator's favourite passage is the heart of the episode and should be emphasised, and the build-up to the
climax should not be interrupted.
Mark it `climax` in the plan if you like; there is no required count or position. Danmaku peaks in the
studied channels cluster on such moments.

## STORY-03 What the title and cover promise is in the cut

Whatever the title and cover promise (the seafood market, the castle, the cliff walk) has to be really in the
episode; this part is fact-checking and is absolute (SKILL.md §三). Why: if the title promises an experience the
footage does not show (a cliff walk that was never done or never filmed), viewers feel misled and say so,
however gripping the title. If the footage cannot carry the promise, change the title or the cover hook, not
the facts. By default give the promised part real weight rather than a few seconds.
Note: `check_pace.py` can report the share and position of shots marked `promise: true` (defaults
`--promise-share` / `--promise-after`, taken from benchmarks); that is a note, not a pass mark.

## STORY-04 The creator's verdicts stay

The creator's real opinion of a place (overpriced, only so-so, "seeing it from outside is enough") stays in
their own words by default; a bad verdict is not softened or replaced by neutral narration. Cards may add facts
(the price, when it rose), not a different opinion. The creator decides what to delete; awkward chat is cut when
the creator asks for it.

## Explanations and cards

The creator wants the information (SKILL.md §二.3: cards are not rationed), and wants it where it makes sense.

**INFO-01 Explanations wait for the picture or the creator's words (also covers INFO-03, INFO-06).** A card or
narration line comes after the thing it explains is on screen, or after the creator has finished saying it, and
it answers what this passage is about. Why: a card that comes before the commentary or the picture confuses
viewers, and one that comes long after the thing appears is late; both have been flagged in review. So: not
before, and not long after.
- A card about something on screen carries `info_at` (source time it is first visible); a card about
  something said carries `said_at` (when the creator finishes saying it). Source times survive re-cuts.
- A card with nothing to point at (background, history) goes over a shot of the place it is about.
- A card that completes a story the creator is telling waits until the story has been told.
- A card unrelated to what is being said here moves to where the related thing is said.
- Note: `check_timing.py` (`no_info_at`, `info_early`) and `check_speech.py` (`card_before_said`) use small
  tolerances by default (about 0.2–0.5 s); they are notes for you to look at.

**INFO-04 What the creator mentions, asks or holds up to the camera gets explained (also covers INFO-07,
OPEN-03).** Why: a fact the creator mentions in passing (for example how a city's tram lines got their colours) or a
question asked on camera is exactly the moment for an explanation card, and a dull stretch is the place for a
small fact or animation; missing these moments has been a repeated review note. By default:
- **A question asked on camera** gets an answer right after it is asked (SKILL.md §四): the plain answer
  first ("现在不是"), then the evidence; a ranking reads better as a small chart than as more words. One you
  cannot answer goes into the delivery note for the creator.
- **A slip of the tongue** (one model number said, another shown): the caption keeps what was said and a correction card says
  what is right and how we know (SKILL.md §三).
- **Something held up** (ticket, receipt, sign, menu): what it is, what it costs or says, where to get it.
- **Directions** (which exit, which turn, which bus): one block a viewer can follow.
- **Things named in passing** (a line, a train type, a brand, an event, a character, a foreign word):
  a short explanation, with a picture where one helps (route diagram, photo, logo); a foreign word with its
  spelling, language and meaning.
- The main subject of a scene (ship, train, building) usually gets its own card.
A candidate list (time, the creator's words, planned card) is useful on a dense episode; it is not required.

**Cards are written for viewers.** Not working notes that only the editor and the creator understand: 「本集最精彩」
says nothing to a viewer, 「塔高 31 米 · 一百年没灭过」 does. Where the talk is thin, the card brings the concrete
fact (who the person was, the ticket price, why the place is famous). A sensitive place or topic (a
cemetery or a disaster memorial, for example) is introduced in a respectful tone.

**INFO-02 Cards are not rationed.** A cap on cards was tried and turned down: the creator wants as much
information as the episode can carry. No limit on how many or how close together. A card stays long enough to
read, longer when the creator asks for more time on it (a card that vanishes too fast is a common note); about
0.25 s per Chinese character, at least 4 s, is the renderer's reference. One card at a time reads best; when
two fall due together, show the one the creator asked about first.
Cards keep off the creator's face and off the passage they love most; check that by eye on the contact sheet,
because `check_overlap.py` only checks that overlay boxes (labels, cards, strip, subtitles) do not intersect each
other. Text too long for the screen goes to the pinned comment (`bilibili-upload.md`).

**INFO-05 Maps and routes.** A route is drawn along the real line that was travelled, never a straight line
between two points, and a place is named to the station or spot actually filmed: this is fact (SKILL.md §三;
why: a straight line across the sea implies the travellers floated there; the actual route has to be checked).
When to show a map is a default: when the creator compares where places are, or a leg by boat, car or train
goes somewhere the viewer cannot picture, show a map inset or route animation while it is said or ridden (the
map belongs on screen during the actual ride, not elsewhere).
The map sits in a corner, off the subject; the map data's licence credit goes in the video description.
The map tool draws a leg that has no waypoints as one straight line, so the rule above fails silently unless
someone looks: a review of published films once found a high-speed rail leg drawn as a
ruler line three times in one episode. Before a long render, look at a still of every leg of the inset map. A
long rail or road leg gets `map_via` points taken from real track data (OpenStreetMap ways of that line,
simplified), checked against one or two stations the line passes; `check_routes.py` lists long legs without
waypoints as a note (`qa.md`). A line that really is straight stays, with one line in the delivery note.
Drawing: `series-style.md`.

**INFO-08 One line of text (an option).** When a single short line says it (a number the creator did not say, a
small aside), a line of text in the creator's register can stand in for a card. It does not stand in for
something the creator did say: look in the transcript first. Style: `series-style.md` (`Line`); `facts.json`
`"kind": "line"`.

## Interaction holds

Wishing and ritual moments (ema plaques, omikuji, coin throws, lanterns, fireworks, a first sunrise) invite
viewers to type their own wish. By default leave a few seconds there with nothing on top but the captions.

## Film, anime and game locations

Mention a verified location in a card or narration (the work and the scene). Verification is fact and
absolute (SKILL.md §三): check online that the place really appears in the work; look-alikes and viewer
comments are not proof. Viewers who recognise a place comment in the first seconds.

**STORY-02 Side-by-side.** Show the work's frame next to the matching shot, labelled with the work and
episode (《作品名》TV 第 N 集; a scene name, not a source credit). By default make it reasonably big and leave it a
little longer: about one second longer per place and a larger picture read better than a small, brief inset,
and such comparisons are welcome additions where locations are verified. Keep it off the main subject and off
a card. When the project has no frames, list the places and ask the creator for images in one batch.

## History, maps and evidence (STORY-01)

When the picture shows a historic route, a map or a museum panel, extend it rather than pass by: who
travelled it, when, for how long, why it mattered, with an evidence shot where there is one (ticket,
timetable, old photo, official page; privacy blurred). Why: these passages are often too short and come too
early, and viewers want the story behind the exhibit (for example the people and decisions behind a historic
event, or a comparison between two famous places). Prefer the creator's own footage of the exhibit; otherwise a
public image with its source saved in project state. Every fact is verified (SKILL.md §三).

## Picture devices

**Vertical footage** in a 16:9 cut: a framed card over a dimmed or blurred copy of the same clip, uncropped,
no black bars (SKILL.md §五).

**Where two shots meet harshly**, these usually work, roughly in this order: a detail bridge (ticket, hand,
sign, food, window); sound first (J-cut) or sound running on (L-cut), without laying the creator's speech over
another line; a match cut on motion, shape or colour; a short effect transition last. The renderer cuts
hard and does none of the J/L-cuts or dissolves (`cutting.md` CUT-07): make them in 剪映 and say so in the
delivery note. Scene-change length: `series-style.md` TRN-03 (a reference, not a limit).

## Ending and wordmark

Each series has one fixed wordmark in the series state. The usual ending: the creator's own verdict on the day,
a question to viewers, a teaser for the next episode over its real footage (the creator's spoken teaser line
where there is one; a finale says the series is complete), and the channel signature; credits and the BGM list
go to the pinned comment. About 15–25 s is the benchmark reference. A one-off episode that should not feel like
a series can keep it simpler. Wording: `series-style.md`.

## Revision rounds

**REV-01 Change only what the creator flagged.** Once the creator has watched a version, the next one changes
what they pointed at and anything that breaks SKILL.md §三; no re-cut, re-ordering, new music or new cold open
unless asked. Why: a version the creator is broadly happy with should not be reworked, and what already works
does not need changing. List each change with its time code in the delivery note.

**REV-02 Give the checks their inputs.** Whichever renderer made the episode, export what the checks in `qa.md`
read where it can (compiled `subs.ass`, `captions.json`, `facts.json` with `info_at` / `said_at`, per-shot
`place`, the cut list, the word transcript). A check whose input is missing is reported "not checked"
(SKILL.md §七), and fixing the export is worth doing when it is cheap.

**REV-03 One video at a time.** Render the video under review; ask before re-rendering several (other
episodes, the Xiaohongshu or YouTube cuts), since the next review may change them all. The creator can lift this
and ask for a full re-render. A cover or opener that does not match the series, or an episode too thin to stand
alone, is mentioned to the creator before rendering.

**REV-04 Review loop.** After the creator's review, fix and re-render that episode. A problem seen once is
recorded in the episode's or series' project state; a general rule is proposed to the creator only when it shows
up a second time (SKILL.md §八).

The loop runs in whatever channel the creator uses for reviews. By default:
- **One thread or conversation per episode.** Every version of that episode goes into the same thread, so the
  history of notes and versions stays together.
- **Each version says what changed**, item by item against the numbers of the last notes, names the few
  places (about 3) the creator should look at first, and carries a preview or stills. A style choice goes into
  the same thread as an A/B/C comparison picture. The publication package (video, cover, title, text) is one
  message, not seven or eight posts. Why: reviews are often read on a phone, and each version should be one tidy
  thing.
- **Before starting a version, read the creator's notes.** A version passes only when the creator explicitly
  approves the latest version; only then go on (final, other formats, covers). Acknowledge the notes first with a
  short reply saying per note number what will change, then start.

**A new look is shown as a sample first.** A new kind of visual element or a new style (info card, place
label, map animation, cover or opener layout) goes to the creator as a still or a few-second demo; it is rolled
out to the series after they say yes. Other work goes on meanwhile. Why: a style rendered into every episode and
then rejected costs a full round of re-renders (the place-label and opener styles were both picked this way).

**REV-05 The renderer and what it does on its own (also covers QUOTE-01).** `scripts/project_renderer/render_p.py`
is the renderer for the default long-form format; the older `render.py` is retired. Other forms may use a
project's own script and say which in the delivery note. The renderer does not add things on its own: subtitle
shifting, sound effects and keyword-picked quote pop-ups are off unless the creator or a rule turns them on (the
quote pop-up once mistook 「我去的那家…」 for the exclamation 「我去！」; pop up only lines the creator names).
The flash at a change of place and the picture effects in `series-style.md` "Automatic picture effects" are on
by default because those rules say so (`NO_FLASH=1` turns the flash off). Switches used are recorded in
`render_manifest.json`.

Planning files (shot catalog, scene sheet, cue lists, benchmarks folder) help on a complex episode and are
not required; a missing one means its check is "not checked" (SKILL.md §七).

## Danmaku review

Before delivery, watch the cut and ask where you would skip (`craft.md` SCN-02). After the episode has been
public a while, save its danmaku XML from the browser and run `scripts/danmaku_curve.py <file> --duration
<seconds>` (the creator centre's retention curve, when the creator shares it, is the stronger source). Compare
peaks and quiet stretches with what was on screen and write the findings into project state for the next
episode. A finding becomes a skill rule only with the creator's OK (SKILL.md §八).
