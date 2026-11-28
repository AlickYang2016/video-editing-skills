# Place titles for trips outside Japan: layered names and animated entrances

The place label for trips outside Japan. Trips in Japan keep the
variety-show kanji label (`series-style.md`). This look was approved by the creator after two rounds
of demos: bottom-left, white text, no yellow, no sound effects. What follows is that approved preset; where
it does not fit a place, follow the reason given.

## Name hierarchy (top to bottom)

1. Chinese place name, largest. Use the name most searched on the Chinese internet (the established
   Chinese name of a famous beach or church, not a fresh transliteration) so viewers can find the place
   after watching. Name the exact spot the
   footage shows (a lounge, a station hall), not only the hub (`series-style.md` PLACE-06).
2. Where the local language is not English: the local-language name directly under the Chinese, in its
   own spelling and case with every accent (made-up examples: Saint-Éloi–Les Prés; Plaza del Faro Viejo;
   Ålstrøms Havn).
3. Small Chinese line: country · region (甲国 · 乙省).
4. English name in capitals (OLD HARBOUR LIGHTHOUSE); one small line when line 2 is present.
5. English region and country (YI PROVINCE, COUNTRY A) when there is no local-language
   line. Naming the country, not only the region, lets a viewer place it.
6. Coordinates (12°34′N 56°78′E, a placeholder).

Examples (all invented): 丙岛老灯塔 / 甲国 · 乙省 / OLD HARBOUR LIGHTHOUSE / YI PROVINCE, COUNTRY A;
圣埃卢瓦站 / Saint-Éloi–Les Prés / 甲国 · 丁市 / SAINT-ÉLOI–LES PRÉS STATION.
Airports and stations follow the same hierarchy. Spelling is a fact and is checked (SKILL.md §三).

## Entrance styles (mix both across an episode)

- **Typewriter archive (打字机):** optional file-number line, then the Chinese name typed character by
  character in a Fangsong face with a blinking block cursor, then the smaller lines typed in a monospace
  face; a thin rule draws in above the block.
- **Coordinates, cinematic (坐标电影感):** the coordinates scramble and lock, a thin line draws out, the
  English lines fade up, and the Chinese name resolves from wide letter-spacing and blur into a heavy serif.

Both: a soft dark vignette behind the block keeps small lines readable on bright shots; glow kept small;
fade out at the end. In the demos the archive card with a red stamp was not picked, and the approved version
had no typewriter clicks or stamp sounds.

Alternating the two styles across places (by importance or rhythm) keeps an episode from feeling
repetitive. While a label occupies the lower left, the dialogue caption moves to the lower right.

Reference implementation: the project's local `tools/place_anim.py` (`dialogues(style, ...)` with
`style="typewriter"` or `"coords"`; ignore its click-track output). It is project code, not shipped in this
skill.

A sight with a place title usually also gets a few sentences of explanation while it is on screen
(`storytelling.md`): the creator's own line where it was said, otherwise a card, one line of text or narration over an
evidence shot. Cards are not rationed.
